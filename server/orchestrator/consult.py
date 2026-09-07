"""상담 협업 — 하나의 금융 목적을 여러 금융사 AI 로 나눠 보내고 반환값만으로 종합한다.

실행 workflow(dispatch.py)와 나란히 서는 두 번째 실행 경로다. 둘의 차이는 끝이 정해져
있는지다. 실행은 선언된 step DAG 를 접수번호까지 밀고 가면 끝나지만, 상담은 사용자가
조건을 바꾸고 기관을 넣고 빼는 동안 계속된다 — 그래서 사전 선언된 step 이 아니라 매 턴의
라우팅 결정이 대상과 조건을 정한다.

느슨해지는 것은 흐름뿐이고 안전장치는 같다.
- 대상은 등록된 상담 AI 중 사용자가 Workspace 에 담은 것에서만 고른다. 라우터가 지어낸
  기관 id 는 여기서 탈락한다 — 모델 출력은 데이터이지 명령이 아니다 (CLAUDE.md).
- 각 기관에 나가는 필드는 minimize 의 교집합을 그대로 지난다. 상담에서 두 범위는 "기관이
  정책으로 선언한 요구 필드"와 "사용자가 이번에 실제로 말한 것"이다. 사용자가 말하지 않은
  것은 물론이고, 그 기관이 받겠다고 선언하지 않은 조건도 나가지 않는다.
- 위임장(mandate)은 없다. 상담 capability 는 can_execute=false 이고, 기관의 상태를 바꾸지
  않는 요청에 실행 승인을 요구하면 승인이 무엇을 뜻하는지가 흐려진다.
"""

import asyncio
import json
from dataclasses import dataclass
from uuid import uuid4

import httpx

from server.orchestrator import (
    a2a_client,
    audit,
    brain,
    capabilities,
    minimize,
    registry,
    work,
)
from server.orchestrator.db import connect, now
from server.orchestrator.registry import RegisteredAgent
from server.orchestrator.work import WorkKind, WorkStatus

CONSTRAINT_PREFIX = "constraints."
# 라우터에 넘기는 이전 기록 — 전부 넣으면 프롬프트가 커지고 오래된 조건이 되살아난다
HISTORY_DEPTH = 4
QUERY = "query"
COMPARE = "compare"


class ConsultError(Exception):
    """code: agent_not_available | thread_not_found | capability_not_consultable"""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def consult_capabilities() -> list[str]:
    """상담 capability — 기관 상태를 바꾸지 않는 능력이 곧 상담이다.

    목록을 따로 두지 않는 이유는 두 벌이 되면 언젠가 어긋나기 때문이다. 새 상담 영역을
    capability 어휘에 추가하면 이 경로가 자동으로 그것을 다룬다.
    """
    return sorted(
        capability_id
        for capability_id, item in capabilities.CAPABILITIES.items()
        if not item.can_execute
    )


def constraint_fields(capability_id: str) -> list[str]:
    """그 영역에서 오갈 수 있는 조건 이름 — capability 어휘가 그대로 라우터의 어휘가 된다."""
    return sorted(
        field[len(CONSTRAINT_PREFIX) :]
        for field in capabilities.get(capability_id).fields_vocab
        if field.startswith(CONSTRAINT_PREFIX)
    )


def capability_of(agent: RegisteredAgent) -> str | None:
    """이 기관이 선언한 상담 capability. 상담 AI 하나는 한 영역을 담당한다."""
    return next(
        (item for item in consult_capabilities() if agent.policy.declares(item)), None
    )


@dataclass(frozen=True)
class Advisor:
    """등록된 상담 AI 하나 — 어느 기관의 어느 영역이고, 무엇을 받는지."""

    agent_id: str
    name: str
    institution: str | None
    capability_id: str
    capability_name: str
    accepts: list[str]


@dataclass(frozen=True)
class Match:
    """목적 하나에 대한 추천 결과. 능력은 LLM 이 고르고 기관은 레지스트리가 정한다."""

    goal: str
    matched: bool
    capability_id: str | None
    capability_name: str | None
    reason: str
    recommended: list[Advisor]
    not_recommended: list[tuple[Advisor, str]]


@dataclass(frozen=True)
class Thread:
    id: str
    session_id: str
    capability_id: str
    agent_ids: list[str]
    constraints: dict
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Turn:
    id: str
    thread_id: str
    seq: int
    message: str
    plan: dict
    responses: list[dict]
    comparison: str | None
    created_at: str


def available_advisors(
    *, session_id: str | None = None, capability_id: str | None = None
) -> list[Advisor]:
    """등록된 상담 AI. capability 를 주면 그 영역을 담당하는 곳만 돌려준다."""
    found: list[Advisor] = []
    for item in consult_capabilities():
        if capability_id is not None and item != capability_id:
            continue
        name = capabilities.get(item).name
        for agent in registry.find_by_capability(item, session_id=session_id):
            found.append(
                Advisor(
                    agent_id=agent.id,
                    name=agent.name,
                    institution=agent.institution,
                    capability_id=item,
                    capability_name=name,
                    accepts=sorted(agent.policy.requires(item)),
                )
            )
    return sorted(found, key=lambda item: item.agent_id)


async def match(*, session_id: str, goal: str) -> Match:
    """목적을 수행할 능력을 고르고, 그 능력을 가진 등록 기관을 추천한다.

    분업이 핵심이다 — 능력은 LLM 이 고르고(자연어 해석), 기관은 registry 가 정한다(결정론).
    등록이 수백 개가 되어도 프롬프트에 들어가는 것은 능력 목록뿐이고, 모델이 없는 기관을
    지어낼 여지도 없다.
    """
    advisors = available_advisors(session_id=session_id)
    catalog = [
        {
            "capability_id": capability_id,
            "name": capabilities.get(capability_id).name,
            "conditions": constraint_fields(capability_id),
        }
        # 등록 기관이 하나도 없는 능력은 후보가 아니다 — 없는 능력을 추천해야 소용이 없다
        for capability_id in sorted({item.capability_id for item in advisors})
    ]
    verdict = (
        await brain.match_capability(session_id=session_id, goal=goal, catalog=catalog)
        if catalog
        else {"matched": False, "capability_id": "", "goal": goal, "reason": "등록된 상담 AI 가 없다"}
    )

    # 모델이 지목한 능력도 어휘와 대조해서만 쓴다
    known = {item["capability_id"] for item in catalog}
    capability_id = verdict["capability_id"] if verdict["capability_id"] in known else None
    matched = bool(verdict["matched"]) and capability_id is not None

    recommended = [item for item in advisors if item.capability_id == capability_id]
    not_recommended = [
        (item, f"{item.capability_name.replace('·추천', '')} 담당이라 이 목적에는 선별되지 않았다")
        for item in advisors
        if item.capability_id != capability_id
    ]
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.CONSULT_MATCHED,
        detail={
            "goal": goal,
            "matched": matched,
            "capability": capability_id,
            "reason": verdict["reason"],
            "recommended": [item.agent_id for item in recommended],
            "not_recommended": [item.agent_id for item, _ in not_recommended],
        },
    )
    return Match(
        goal=verdict["goal"].strip() or goal,
        matched=matched,
        capability_id=capability_id,
        capability_name=capabilities.get(capability_id).name if capability_id else None,
        reason=verdict["reason"],
        recommended=recommended,
        not_recommended=not_recommended,
    )


def open_thread(*, session_id: str, capability_id: str, agent_ids: list[str]) -> Thread:
    """추천받은 조합으로 스레드를 연다. 그 영역을 담당하지 않는 기관은 담기지 않는다."""
    if capability_id not in consult_capabilities():
        raise ConsultError(
            "capability_not_consultable", f"상담 능력이 아니다: {capability_id}"
        )
    chosen = _validated(session_id, capability_id, agent_ids)
    thread = Thread(
        id=uuid4().hex,
        session_id=session_id,
        capability_id=capability_id,
        agent_ids=chosen,
        constraints={},
        created_at=now(),
        updated_at=now(),
    )
    with connect() as conn:
        conn.execute(
            "INSERT INTO consult_threads (id, session_id, capability_id, agent_ids,"
            " constraints, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                thread.id,
                thread.session_id,
                thread.capability_id,
                json.dumps(thread.agent_ids),
                json.dumps(thread.constraints, ensure_ascii=False),
                thread.created_at,
                thread.updated_at,
            ),
        )
    audit.record(
        session_id=session_id,
        actor="user",
        type=audit.CONSULT_OPENED,
        detail={
            "thread_id": thread.id,
            "capability": capability_id,
            "agent_ids": chosen,
        },
    )
    return thread


def get_thread(thread_id: str, *, session_id: str) -> Thread | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM consult_threads WHERE id = ? AND session_id = ?",
            (thread_id, session_id),
        ).fetchone()
    return _to_thread(row) if row is not None else None


def latest_thread(*, session_id: str) -> Thread | None:
    """세션의 마지막 스레드 — 화면이 새로고침 뒤 이어서 열 곳이다."""
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM consult_threads WHERE session_id = ?"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (session_id,),
        ).fetchone()
    return _to_thread(row) if row is not None else None


def list_turns(thread_id: str) -> list[Turn]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM consult_turns WHERE thread_id = ? ORDER BY seq", (thread_id,)
        ).fetchall()
    return [_to_turn(row) for row in rows]


async def ask(
    *,
    session_id: str,
    thread_id: str,
    message: str,
    agent_ids: list[str] | None = None,
    http_client: httpx.AsyncClient,
) -> Turn:
    """사용자의 한 마디를 라우팅해 선별된 기관에만 묻고, 돌아온 것만으로 종합한다."""
    thread = get_thread(thread_id, session_id=session_id)
    if thread is None:
        raise ConsultError("thread_not_found", f"상담 스레드를 찾을 수 없다: {thread_id}")
    if agent_ids is not None:
        thread = _set_agents(
            thread, _validated(session_id, thread.capability_id, agent_ids)
        )

    candidates = [
        agent
        for agent in registry.find_by_capability(
            thread.capability_id, session_id=session_id
        )
        if agent.id in thread.agent_ids
    ]
    plan = await brain.plan_consult(
        session_id=session_id,
        message=message,
        candidates=[
            {"agent_id": item.id, "name": item.name, "institution": item.institution}
            for item in candidates
        ],
        constraints=thread.constraints,
        constraint_fields=constraint_fields(thread.capability_id),
        history=_history(thread.id),
    )

    action = plan["action"] if plan["action"] in {QUERY, COMPARE} else QUERY
    # 라우터가 지목한 id 는 Workspace 후보와 대조해서만 쓴다 — 지어낸 기관은 여기서 사라진다
    by_id = {item.id: item for item in candidates}
    selected = [by_id[item] for item in dict.fromkeys(plan["targets"]) if item in by_id]
    constraints = {
        key: plan["constraints"][key]
        for key in constraint_fields(thread.capability_id)
        if plan["constraints"].get(key) is not None
    }
    goal = plan["goal"].strip() or message

    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.ROUTED,
        detail={
            "thread_id": thread.id,
            "capability": thread.capability_id,
            "action": action,
            "candidates": [item.id for item in candidates],
            "selected": [item.id for item in selected],
            "constraints": constraints,
            "reason": plan["reason"],
        },
    )

    if action == COMPARE or not selected:
        responses = _last_responses(thread.id)
    else:
        responses = list(
            await asyncio.gather(
                *(
                    _consult(
                        session_id=session_id,
                        thread=thread,
                        agent=agent,
                        goal=goal,
                        constraints=constraints,
                        http_client=http_client,
                    )
                    for agent in selected
                )
            )
        )

    comparison = None
    answered = [item for item in responses if item["status"] == "ok"]
    if len(answered) >= 2 or (action == COMPARE and answered):
        result = await brain.compare_advice(
            session_id=session_id, question=message, responses=_for_comparison(answered)
        )
        comparison = result.text
        audit.record(
            session_id=session_id,
            actor="hub",
            type=audit.CONSULT_COMPARED,
            detail={
                "thread_id": thread.id,
                "agent_ids": [item["agent_id"] for item in answered],
            },
        )

    _set_constraints(thread, constraints)
    return _save_turn(
        thread=thread,
        message=message,
        plan={
            "action": action,
            "goal": goal,
            "constraints": constraints,
            "reason": plan["reason"],
            "selected": [
                {"agent_id": item.id, "name": item.name, "institution": item.institution}
                for item in selected
            ],
            "not_selected": [
                {"agent_id": item.id, "name": item.name, "institution": item.institution}
                for item in candidates
                if item not in selected
            ],
        },
        responses=responses,
        comparison=comparison,
    )


async def _consult(
    *,
    session_id: str,
    thread: Thread,
    agent: RegisteredAgent,
    goal: str,
    constraints: dict,
    http_client: httpx.AsyncClient,
) -> dict:
    """기관 하나에 상담을 위임한다. 나가는 것은 최소화를 통과한 필드뿐이다."""
    thread_id = thread.id
    capability_id = thread.capability_id
    payload = {"goal": goal, **({"constraints": constraints} if constraints else {})}
    given = frozenset(path for path, _ in minimize.leaves(payload))
    filtered = minimize.filter_payload(
        payload,
        requires=agent.policy.requires(capability_id),
        # 상담에서 사용자의 동의는 별도 화면이 아니라 이번에 스스로 말한 것 자체다
        consent_fields=given,
        session_id=session_id,
        agent_id=agent.id,
        step_id=thread_id,
    )
    sent = sorted(path for path, _ in minimize.leaves(filtered))
    blocked = sorted(given - set(sent))
    capability = capabilities.get(capability_id)
    reason = f"{agent.institution} 상품에서 조건에 맞는 것을 찾기 위해"

    # 상담도 그 기관에 들어간 요청이다 — 기업 콘솔의 요청함이 보는 것과 같은 Work 로 남긴다
    opened = work.create_work(
        session_id=session_id,
        kind=WorkKind.DELEGATION,
        title=f"{agent.name} — {capability.name}",
        status=WorkStatus.IN_PROGRESS,
        agent_id=agent.id,
        detail={"thread_id": thread_id, "capability": capability_id, "reason": reason},
    )
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DELEGATION_STARTED,
        work_id=opened.id,
        detail={
            "thread_id": thread_id,
            "agent_id": agent.id,
            "capability": capability_id,
            "reason": reason,
            "fields": sent,
        },
    )
    reply = await a2a_client.open_task(
        agent=agent, skill_id=capability_id, payload=filtered, http_client=http_client
    )
    succeeded = reply.status == a2a_client.OK
    closed = work.transition(
        opened.id,
        WorkStatus.FILED if succeeded else WorkStatus.FAILED,
        detail_patch={
            "result_type": capability.result_type,
            "elapsed_ms": reply.elapsed_ms,
            **(
                {"recommended_count": len(reply.data.get("recommendations", []))}
                if succeeded
                else {"code": "not_accepted", "message": reply.data.get("message", "")}
            ),
        },
    )
    audit.record(
        session_id=session_id,
        actor=f"agent:{agent.id}",
        type=audit.DELEGATION_SUCCEEDED if succeeded else audit.DELEGATION_FAILED,
        work_id=closed.id,
        detail={
            "thread_id": thread_id,
            "agent_id": agent.id,
            "capability": capability_id,
            "result_type": capability.result_type,
            "elapsed_ms": reply.elapsed_ms,
        },
    )
    return {
        "agent_id": agent.id,
        "name": agent.name,
        "institution": agent.institution,
        "status": "ok" if succeeded else "failed",
        "sent_fields": sent,
        "blocked_fields": blocked,
        "elapsed_ms": reply.elapsed_ms,
        "data": reply.data if succeeded else {},
        "error": None if succeeded else reply.data.get("message"),
    }


def _for_comparison(responses: list[dict]) -> list[dict]:
    """비교에 넣는 것은 각 기관이 반환한 추천과 그 근거뿐이다 — 카탈로그는 넘기지 않는다.

    담는 필드는 도메인 공통의 표시 계약(headline·benefits)뿐이다. 상세 필드는 영역마다
    다르므로(연회비·금리·만기) 특정 영역의 필드를 여기 적으면 다른 영역의 종합이 깨진다.
    """
    return [
        {
            "agent_id": item["agent_id"],
            "institution": item["institution"],
            "matched": item["data"].get("matched", False),
            "no_match_reason": item["data"].get("no_match_reason"),
            "advice": item["data"].get("advice", ""),
            "recommendations": [
                {
                    key: product[key]
                    for key in (
                        "product_id",
                        "name",
                        "headline",
                        "benefits",
                        "match_reason",
                        "highlights",
                    )
                }
                for product in item["data"].get("recommendations", [])
            ],
        }
        for item in responses
    ]


def _validated(session_id: str, capability_id: str, agent_ids: list[str]) -> list[str]:
    available = {
        item.agent_id
        for item in available_advisors(session_id=session_id, capability_id=capability_id)
    }
    unknown = [item for item in agent_ids if item not in available]
    if unknown:
        raise ConsultError(
            "agent_not_available",
            f"이 영역의 상담을 담당하는 등록 기관이 아니다: {', '.join(unknown)}",
        )
    return list(dict.fromkeys(agent_ids))


def _history(thread_id: str) -> list[dict]:
    return [
        {
            "message": turn.message,
            "action": turn.plan["action"],
            "targets": [item["agent_id"] for item in turn.plan["selected"]],
            "constraints": turn.plan["constraints"],
        }
        for turn in list_turns(thread_id)[-HISTORY_DEPTH:]
    ]


def _last_responses(thread_id: str) -> list[dict]:
    turns = list_turns(thread_id)
    return turns[-1].responses if turns else []


def _set_agents(thread: Thread, agent_ids: list[str]) -> Thread:
    with connect() as conn:
        conn.execute(
            "UPDATE consult_threads SET agent_ids = ?, updated_at = ? WHERE id = ?",
            (json.dumps(agent_ids), now(), thread.id),
        )
    return Thread(**{**thread.__dict__, "agent_ids": agent_ids})


def _set_constraints(thread: Thread, constraints: dict) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE consult_threads SET constraints = ?, updated_at = ? WHERE id = ?",
            (json.dumps(constraints, ensure_ascii=False), now(), thread.id),
        )


def _save_turn(
    *, thread: Thread, message: str, plan: dict, responses: list[dict], comparison: str | None
) -> Turn:
    turn = Turn(
        id=uuid4().hex,
        thread_id=thread.id,
        seq=len(list_turns(thread.id)) + 1,
        message=message,
        plan=plan,
        responses=responses,
        comparison=comparison,
        created_at=now(),
    )
    with connect() as conn:
        conn.execute(
            "INSERT INTO consult_turns (id, thread_id, session_id, seq, message, plan,"
            " responses, comparison, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                turn.id,
                turn.thread_id,
                thread.session_id,
                turn.seq,
                turn.message,
                json.dumps(turn.plan, ensure_ascii=False),
                json.dumps(turn.responses, ensure_ascii=False),
                turn.comparison,
                turn.created_at,
            ),
        )
    return turn


def _to_thread(row) -> Thread:
    return Thread(
        id=row["id"],
        session_id=row["session_id"],
        capability_id=row["capability_id"],
        agent_ids=json.loads(row["agent_ids"]),
        constraints=json.loads(row["constraints"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _to_turn(row) -> Turn:
    return Turn(
        id=row["id"],
        thread_id=row["thread_id"],
        seq=row["seq"],
        message=row["message"],
        plan=json.loads(row["plan"]),
        responses=json.loads(row["responses"]),
        comparison=row["comparison"],
        created_at=row["created_at"],
    )
