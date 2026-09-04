"""Capability workflow를 웨이브 병렬로 전진시키는 위임 상태 기계."""

import asyncio
import json
from dataclasses import dataclass
from datetime import date
from uuid import uuid4

import httpx

from server.orchestrator import a2a_client, audit, capabilities, consent, discovery, mandate, minimize, profile, registry, work
from server.orchestrator.a2a_client import AgentReply
from server.orchestrator.db import connect, now
from server.orchestrator.work import Work, WorkKind, WorkStatus
from server.orchestrator.workflows import PayloadContext, Step, WorkflowDef

RELAY_SOURCE_FAILED = "relay_source_failed"
STRUCTURED_PAYLOAD_INVALID = "structured_payload_invalid"
NOT_ACCEPTED = "not_accepted"
INTERNAL_ERROR = "internal_error"

# delegations.state -> 복원할 AgentReply.status. 모르는 state 는 ok 로 취급하지 않는다.
_RESTORED_STATUS = {"completed": a2a_client.OK, "awaiting_input": a2a_client.INPUT_REQUIRED, "failed": a2a_client.FAILED}

class RelaySourceError(ValueError):
    code = RELAY_SOURCE_FAILED


@dataclass(frozen=True)
class AdvanceOutcome:
    resolution: discovery.Resolution
    replies: dict[str, AgentReply]
    works: list[Work]
    receipts: dict[str, str]
    finished: bool


@dataclass(frozen=True)
class _Result:
    step: Step
    work: Work
    reply: AgentReply | None
    receipt: str | None


async def advance(*, session_id: str, workflow: WorkflowDef, mandate_id: str, http_client: httpx.AsyncClient) -> AdvanceOutcome:
    replies, existing = _restore(session_id, workflow.id)
    produced, receipts, wave = [], {}, 0
    while True:
        resolution = discovery.resolve(workflow, session_id=session_id, replies=replies)
        runnable = [item for item in resolution.resolved if item.step.id not in existing and (item.step.depends_on is None or existing.get(item.step.depends_on) == "completed")]
        if not runnable:
            break
        results = await asyncio.gather(*(_delegate(session_id, workflow, item, mandate_id, http_client, wave, replies) for item in runnable), return_exceptions=True)
        for item, result in zip(runnable, results, strict=True):
            if isinstance(result, BaseException):
                result = _crashed(session_id, workflow.id, item, wave, result)
            produced.append(result.work)
            existing[result.step.id] = (
                "completed" if result.work.status is WorkStatus.FILED
                else "awaiting_input" if result.work.status is WorkStatus.AWAITING_INPUT
                else "failed"
            )
            if result.reply is not None:
                replies[result.step.id] = result.reply
            if result.receipt is not None:
                receipts[result.step.id] = result.receipt
        wave += 1
    public = {step_id: _public_reply(reply) for step_id, reply in replies.items()}
    finished = not any(state == "awaiting_input" for state in existing.values()) and not any(
        item.step.id not in existing for item in resolution.resolved
    )
    return AdvanceOutcome(resolution, public, produced, receipts, finished)


async def _delegate(session_id, workflow, resolved, mandate_id, http_client, wave, replies):
    step, agent = resolved.step, resolved.agent
    try:
        granted = consent.require_consent(session_id=session_id, step_id=step.id, agent_id=agent.id)
        mandate.verify_mandate(mandate_id, session_id=session_id, step_id=step.id, capability=step.capability)
        current = registry.get_agent(agent.id, session_id=session_id)
        if current is None or not current.policy.declares(step.capability) or not any(skill["id"] == step.capability for skill in current.skills):
            raise ValueError("확정 기관의 등록·capability·정책 재검증에 실패했다")
        payload = step.payload(_payload_context(session_id, workflow, granted.scope))
        if step.relay is not None:
            payload = _relay(session_id, workflow, step, payload, replies)
        requires = current.policy.requires(step.capability)
        fields = consent.granted_fields(granted, step.id)
        filtered = minimize.filter_payload(payload, requires=requires, consent_fields=fields, session_id=session_id, agent_id=agent.id, step_id=step.id)
        if step.structured_only and not _structured_payload_is_valid(payload, filtered, requires & fields):
            return _blocked(session_id, workflow.id, step, agent, wave, STRUCTURED_PAYLOAD_INVALID, "정형 payload가 아니다")
    except (consent.ConsentError, mandate.MandateError, ValueError) as error:
        return _blocked(session_id, workflow.id, step, agent, wave, getattr(error, "code", INTERNAL_ERROR), str(error))

    opened = _open_work(session_id, workflow.id, step, agent, wave)
    sent = sorted(path for path, _ in minimize.leaves(filtered))
    blocked = sorted(set(path for path, _ in minimize.leaves(payload)) - set(sent))
    _insert_delegation(session_id, workflow.id, step, agent.id, opened.id, sent, blocked)
    audit.record(session_id=session_id, actor="hub", type=audit.DELEGATION_STARTED, work_id=opened.id, detail={"step_id": step.id, "agent_id": agent.id, "capability": step.capability, "reason": step.reason, "wave": wave, "fields": sent})
    reply = await a2a_client.open_task(agent=agent, skill_id=step.capability, payload=filtered, http_client=http_client)
    audit.record(session_id=session_id, actor="hub", type=audit.TASK_STATE_CHANGED, work_id=opened.id, detail={"step_id": step.id, "agent_id": agent.id, "a2a_task_id": reply.task_id, "state": reply.task_state})
    if reply.status == a2a_client.INPUT_REQUIRED:
        needs = reply.needs or {"fields": [], "purpose": ""}
        requested = frozenset(needs["fields"])
        allowed = current.policy.optional(step.capability)
        if not requested <= allowed:
            closed = work.transition(opened.id, WorkStatus.FAILED, detail_patch={"code": "input_rejected", "message": "정책의 optional 에 없는 필드를 요구했다"})
            audit.record(session_id=session_id, actor="hub", type=audit.INPUT_REJECTED, work_id=closed.id, detail={"step_id": step.id, "agent_id": agent.id, "requested": sorted(requested), "allowed": sorted(allowed), "reason": "정책의 optional 에 없는 필드를 요구했다"})
            _update_delegation(session_id, workflow.id, step.id, "failed", reply)
            return _Result(step, closed, reply, None)
        closed = work.transition(opened.id, WorkStatus.AWAITING_INPUT, detail_patch={"needs": needs})
        _update_delegation(session_id, workflow.id, step.id, "awaiting_input", reply, needs=needs)
        audit.record(session_id=session_id, actor="hub", type=audit.INPUT_REQUESTED, work_id=closed.id, detail={"step_id": step.id, "agent_id": agent.id, "a2a_task_id": reply.task_id, "fields": sorted(requested), "purpose": needs["purpose"]})
        return _Result(step, closed, reply, None)

    capability = capabilities.get(step.capability)
    receipt = _receipt(reply, capability.receipt_key)
    success = reply.status == a2a_client.OK and reply.data.get("accepted") is not False and (capability.receipt_key is None or receipt is not None)
    if success:
        closed = work.transition(opened.id, WorkStatus.FILED, detail_patch={"receipt_number": receipt, "elapsed_ms": reply.elapsed_ms, "result_type": capability.result_type, **_outcome(capability, reply)})
        audit.record(session_id=session_id, actor="hub", type=audit.DELEGATION_SUCCEEDED, work_id=closed.id, detail={"step_id": step.id, "agent_id": agent.id, "capability": step.capability, "receipt_number": receipt, "elapsed_ms": reply.elapsed_ms})
        state = "completed"
        if step.deadline_spec:
            _create_deadline_work(session_id, step.deadline_spec, reply)
    else:
        failure = _failure(reply)
        closed = work.transition(opened.id, WorkStatus.FAILED, detail_patch={**failure, "elapsed_ms": reply.elapsed_ms})
        audit.record(session_id=session_id, actor="hub", type=audit.DELEGATION_FAILED, work_id=closed.id, detail={"step_id": step.id, "agent_id": agent.id, "capability": step.capability, **failure})
        state = "failed"
    _update_delegation(session_id, workflow.id, step.id, state, reply)
    return _Result(step, closed, reply, receipt if success else None)


def _relay(session_id, workflow, step, payload, replies):
    relay = step.relay
    source_reply = replies.get(relay.from_step)
    if source_reply is None:
        raise RelaySourceError("relay source 응답이 없다")
    source = discovery.resolve(workflow, session_id=session_id, replies=replies, record_audit=False).resolved_for(relay.from_step)
    if source is None:
        raise RelaySourceError("relay source 기관이 없다")
    carried = []
    if relay.institution_to:
        if not source.agent.institution:
            raise RelaySourceError("relay source 기관명을 확인할 수 없다")
        minimize._put(payload, relay.institution_to, source.agent.institution)
        carried.append(relay.institution_to)
    flattened = dict(minimize.leaves(source_reply.data))
    for source_path, target_path in relay.fields.items():
        if not source.agent.policy.may_share(source_path, to_capability=step.capability):
            audit.record(session_id=session_id, actor="hub", type=audit.POLICY_BLOCKED, detail={"from_step": relay.from_step, "to_step": step.id, "field": source_path, "to_capability": step.capability, "reason": "소스 기관이 이 필드의 재공유를 선언하지 않았다"})
            continue
        if source_path not in flattened:
            raise RelaySourceError(f"relay source 값이 없다: {source_path}")
        minimize._put(payload, target_path, flattened[source_path])
        carried.append(target_path)
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.RELAY_STARTED,
        detail={
            "from_step": relay.from_step,
            "to_step": step.id,
            "carried": carried,
            "requester_institution": source.agent.institution,
        },
    )
    return payload


def _payload_context(session_id, workflow, scope):
    stored = profile.load_profile(session_id)
    diagnosed = next(item for item in work.list_works(session_id) if item.kind is WorkKind.DIAGNOSIS and item.workflow_id == workflow.id)
    chosen = scope.get("choice")
    # 허브는 선택값의 뜻을 모른다 — workflow 의 Choice 선언이 그것을 payload 용 항목으로 되돌린다
    choice = workflow.choice.options[chosen] if workflow.choice is not None and chosen is not None else None
    return PayloadContext(session_id, stored, diagnosed.detail, choice)


def _open_work(session_id, workflow_id, step, agent, wave):
    return work.create_work(session_id=session_id, workflow_id=workflow_id, kind=WorkKind.DELEGATION, title=f"{agent.name} — {capabilities.get(step.capability).name}", status=WorkStatus.IN_PROGRESS, agent_id=agent.id, detail={"step_id": step.id, "capability": step.capability, "reason": step.reason, "wave": wave})


def _blocked(session_id, workflow_id, step, agent, wave, code, message):
    opened = _open_work(session_id, workflow_id, step, agent, wave)
    closed = work.transition(opened.id, WorkStatus.FAILED, detail_patch={"code": code, "message": message})
    _insert_delegation(session_id, workflow_id, step, agent.id, opened.id, [], [])
    _update_delegation(session_id, workflow_id, step.id, "failed", None)
    audit.record(session_id=session_id, actor="hub", type=audit.DELEGATION_FAILED, work_id=closed.id, detail={"step_id": step.id, "agent_id": agent.id, "capability": step.capability, "code": code, "message": message})
    return _Result(step, closed, None, None)


def _crashed(session_id, workflow_id, resolved, wave, error):
    message = f"{type(error).__name__}: {error}"
    with connect() as conn:
        row = conn.execute(
            "SELECT work_id FROM delegations WHERE session_id=? AND workflow_id=? AND step_id=?",
            (session_id, workflow_id, resolved.step.id),
        ).fetchone()
    if row is None:
        return _blocked(session_id, workflow_id, resolved.step, resolved.agent, wave, INTERNAL_ERROR, message)
    current = work.get_work(row["work_id"])
    closed = work.transition(current.id, WorkStatus.FAILED, detail_patch={"code": INTERNAL_ERROR, "message": message}) if current.status is WorkStatus.IN_PROGRESS else current
    _update_delegation(session_id, workflow_id, resolved.step.id, "failed", None)
    audit.record(session_id=session_id, actor="hub", type=audit.DELEGATION_FAILED, work_id=closed.id, detail={"step_id": resolved.step.id, "agent_id": resolved.agent.id, "capability": resolved.step.capability, "code": INTERNAL_ERROR, "message": message})
    return _Result(resolved.step, closed, None, None)


def _insert_delegation(session_id, workflow_id, step, agent_id, work_id, sent, blocked):
    timestamp = now()
    with connect() as conn:
        conn.execute("INSERT INTO delegations VALUES (?, ?, ?, ?, ?, ?, ?, NULL, NULL, 'open', ?, ?, NULL, NULL, ?, ?)", (uuid4().hex, session_id, work_id, workflow_id, step.id, agent_id, step.capability, json.dumps(sent), json.dumps(blocked), timestamp, timestamp))


def _update_delegation(session_id, workflow_id, step_id, state, reply, *, needs=None):
    with connect() as conn:
        conn.execute("UPDATE delegations SET state=?, a2a_task_id=COALESCE(?, a2a_task_id), a2a_context_id=COALESCE(?, a2a_context_id), needs=?, reply=?, updated_at=? WHERE session_id=? AND workflow_id=? AND step_id=?", (state, reply.task_id if reply else None, reply.context_id if reply else None, json.dumps(needs, ensure_ascii=False) if needs else None, json.dumps(_without_fraud_account_number(reply.data), ensure_ascii=False) if reply and reply.data else None, now(), session_id, workflow_id, step_id))


async def resume(*, session_id: str, work_id: str, workflow: WorkflowDef, mandate_id: str, http_client: httpx.AsyncClient) -> AdvanceOutcome:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM delegations WHERE session_id=? AND work_id=?", (session_id, work_id)
        ).fetchone()
    if row is None or row["state"] != "awaiting_input":
        raise ValueError("입력 대기 중인 위임이 아니다")
    step = workflow.step(row["step_id"])
    agent = registry.get_agent(row["agent_id"], session_id=session_id)
    if agent is None:
        raise ValueError("등록된 위임 기관을 찾을 수 없다")
    needs = json.loads(row["needs"])
    requested = frozenset(needs["fields"]) & agent.policy.optional(step.capability)
    extended = consent.extend_consent(
        session_id=session_id, step_id=step.id, fields=needs["fields"]
    )
    try:
        mandate.verify_mandate(
            mandate_id, session_id=session_id, step_id=step.id, capability=step.capability
        )
        payload = step.payload(_payload_context(session_id, workflow, extended.scope))
        filtered = minimize.filter_payload(
            payload, requires=requested, consent_fields=consent.granted_fields(extended, step.id),
            session_id=session_id, agent_id=agent.id, step_id=step.id,
        )
    except mandate.MandateError as error:
        closed = work.transition(work_id, WorkStatus.FAILED, detail_patch={"code": error.code, "message": str(error)})
        _update_delegation(session_id, workflow.id, step.id, "failed", None)
        audit.record(session_id=session_id, actor="hub", type=audit.DELEGATION_FAILED, work_id=work_id, detail={"step_id": step.id, "agent_id": agent.id, "capability": step.capability, "code": error.code, "message": str(error)})
        restored, _ = _restore(session_id, workflow.id)
        resolution = discovery.resolve(workflow, session_id=session_id, replies=restored)
        return AdvanceOutcome(resolution, {}, [closed], {}, True)
    reply = await a2a_client.resume_task(
        agent=agent, task_id=row["a2a_task_id"], context_id=row["a2a_context_id"],
        skill_id=step.capability, payload=filtered, http_client=http_client,
    )
    audit.record(session_id=session_id, actor="hub", type=audit.TASK_RESUMED, work_id=work_id, detail={"step_id": step.id, "agent_id": agent.id, "a2a_task_id": row["a2a_task_id"], "fields": sorted(path for path, _ in minimize.leaves(filtered))})
    capability = capabilities.get(step.capability)
    receipt = _receipt(reply, capability.receipt_key)
    success = reply.status == a2a_client.OK and (
        capability.receipt_key is None or receipt is not None
    )
    closed = work.transition(work_id, WorkStatus.FILED if success else WorkStatus.FAILED, detail_patch={"result_type": capability.result_type, "receipt_number": receipt, "elapsed_ms": reply.elapsed_ms, **_outcome(capability, reply)} if success else _failure(reply))
    _update_delegation(session_id, workflow.id, step.id, "completed" if success else "failed", reply)
    audit.record(session_id=session_id, actor="hub", type=audit.DELEGATION_SUCCEEDED if success else audit.DELEGATION_FAILED, work_id=work_id, detail={"step_id": step.id, "agent_id": agent.id, "capability": step.capability})
    return await advance(session_id=session_id, workflow=workflow, mandate_id=mandate_id, http_client=http_client)


def decline_input(*, session_id: str, work_id: str) -> Work:
    with connect() as conn:
        row = conn.execute("SELECT * FROM delegations WHERE session_id=? AND work_id=?", (session_id, work_id)).fetchone()
    if row is None or row["state"] != "awaiting_input":
        raise ValueError("입력 대기 중인 위임이 아니다")
    closed = work.transition(work_id, WorkStatus.FAILED, detail_patch={"code": "input_declined", "message": "사용자가 추가 제공을 거부했다"})
    _update_delegation(session_id, row["workflow_id"], row["step_id"], "failed", None)
    audit.record(session_id=session_id, actor="hub", type=audit.DELEGATION_FAILED, work_id=work_id, detail={"step_id": row["step_id"], "agent_id": row["agent_id"], "capability": row["capability_id"], "code": "input_declined", "message": "사용자가 추가 제공을 거부했다"})
    return closed


def _restore(session_id, workflow_id):
    replies, states = {}, {}
    with connect() as conn:
        rows = conn.execute("SELECT * FROM delegations WHERE session_id=? AND workflow_id=?", (session_id, workflow_id)).fetchall()
    for row in rows:
        states[row["step_id"]] = row["state"]
        if row["reply"]:
            # 저장된 state 를 그대로 status 로 되돌린다 — 실패한 응답을 ok 로 복원하면
            # discovery 가 그것을 근거로 기관을 확정하고 감사에 없던 사실이 남는다.
            status = _RESTORED_STATUS.get(row["state"], a2a_client.FAILED)
            replies[row["step_id"]] = AgentReply(row["agent_id"], row["capability_id"], status, json.loads(row["reply"]), 0, task_id=row["a2a_task_id"], context_id=row["a2a_context_id"], task_state=row["state"])
    return replies, states


def _outcome(capability: capabilities.Capability, reply: a2a_client.AgentReply) -> dict:
    """기관이 응답에 담아 준 "무엇이 바뀌었는가"를 Work 에 남긴다.

    라벨까지 서버가 준다 — web 이 응답 키를 문장으로 재조립하면 기관이 실제로 말한 것과
    화면이 갈라진다. 기관이 그 키를 주지 않았으면 아무것도 남기지 않는다.
    """
    items = [
        {"label": label, "value": reply.data[key]}
        for key, label in capability.outcome
        if key in reply.data
    ]
    return {"outcome": items} if items else {}


def _receipt(reply, key):
    value = reply.data.get(key) if key else None
    return value if isinstance(value, str) and value else None


def _failure(reply):
    code, message = reply.data.get("code"), reply.data.get("message")
    return {"code": code if isinstance(code, str) and code else NOT_ACCEPTED, "message": message if isinstance(message, str) else ""}


def _structured_payload_is_valid(payload, filtered, allowed):
    return all(path not in allowed or _is_scalar(value) for path, value in minimize.leaves(payload)) and all(_is_scalar(value) for _, value in minimize.leaves(filtered))


def _is_scalar(value):
    return value is None or isinstance(value, (str, int, float, bool))


def _create_deadline_work(session_id, spec_id, reply):
    basis = _basis_date(reply)
    if basis is not None:
        try:
            return work.create_deadline_work(session_id=session_id, spec_id=spec_id, basis_date=basis, detail_extra={"source_agent_id": reply.agent_id})
        except OverflowError:
            pass
    audit.record(session_id=session_id, actor="hub", type=audit.DEADLINE_BASIS_UNREADABLE, detail={"agent_id": reply.agent_id, "spec_id": spec_id, "message": "응답의 기산일로 시한 Work 를 만들지 못했다"})
    return None


def _basis_date(reply):
    submission = reply.data.get("written_submission")
    raw = submission.get("basis_date") if isinstance(submission, dict) else None
    if not isinstance(raw, str) or not raw:
        raw = reply.data.get("received_at")
    try:
        return date.fromisoformat(raw[:10]) if isinstance(raw, str) else None
    except ValueError:
        return None


def _public_reply(reply):
    return AgentReply(reply.agent_id, reply.skill_id, reply.status, _without_fraud_account_number(reply.data), reply.elapsed_ms, reply.needs, reply.task_id, reply.context_id, reply.task_state)


def _without_fraud_account_number(value, *, inside_fraud_account=False):
    if isinstance(value, dict):
        return {key: _without_fraud_account_number(item, inside_fraud_account=inside_fraud_account or key == "fraud_account") for key, item in value.items() if not (inside_fraud_account and key == "account_number")}
    if isinstance(value, list):
        return [_without_fraud_account_number(item, inside_fraud_account=inside_fraud_account) for item in value]
    return value
