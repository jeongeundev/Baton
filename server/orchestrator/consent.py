"""착수 동의 게이트 — 승인 ① (ADR-006).

"동의 없이 위임 없음"은 LLM 이 대화로 확인하는 것이 아니라 이 파일이 강제한다. 위임 직전에
require_consent 를 통과하지 못하면 그 에이전트에게는 아무것도 나가지 않는다. 검증을 건너뛰는
인자는 두지 않는다 — 우회 경로가 하나라도 있으면 ADR-006 의 주장 전체가 무력화된다.

동의 범위는 "어느 에이전트에게 어떤 필드가 나가는가"다. 동의 카드는 이 값을 그대로 보여주고,
minimize 는 이 값을 두 겹 교집합의 한쪽으로 쓴다 — 화면에 보여준 것과 실제로 나가는 것이
같은 데이터에서 나온다.

세션당 활성 동의는 하나다. 승인 이력이 여러 벌 살아 있으면 "지금 승인된 범위"가 무엇인지
말할 수 없고, 철회(Reversal)가 무엇을 되돌리는지도 흐려진다.
"""

import json
from dataclasses import dataclass
from uuid import uuid4

from server.orchestrator import audit, capabilities
from server.orchestrator.db import connect, now
from server.orchestrator.discovery import Resolution


class ConsentError(Exception):
    """code: no_consent | revoked | step_out_of_scope | agent_mismatch"""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class Consent:
    id: str
    session_id: str
    scope: dict
    granted_at: str
    revoked_at: str | None


def build_consent_scope(
    resolution: Resolution, *, payload_paths: dict[str, frozenset[str]]
) -> dict:
    """발견된 기관과 실행 중 확정될 역할을 step 단위 동의 범위로 만든다."""
    resolved = {item.step.id: item for item in resolution.resolved}
    pending = {item.step.id: item for item in resolution.pending}
    steps = []
    for step_id in [*resolved, *pending]:
        if step_id in resolved:
            item = resolved[step_id]
            step, agent = item.step, item.agent
            fields = agent.policy.requires(step.capability)
            binding, role = "resolved", None
            agent_id, agent_name = agent.id, agent.name
        else:
            item = pending[step_id]
            step = item.step
            fields = payload_paths[step.id]
            binding, role = "pending", item.role
            agent_id = agent_name = None
        steps.append({
            "step_id": step.id,
            "capability": step.capability,
            "capability_name": capabilities.get(step.capability).name,
            "binding": binding,
            "agent_id": agent_id,
            "agent_name": agent_name,
            "role": role,
            "reason": step.reason,
            "fields": sorted(fields),
        })
    return {"workflow_id": resolution.workflow_id, "steps": steps}


def grant_consent(*, session_id: str, scope: dict) -> Consent:
    """착수 동의를 승인한다. 같은 세션의 이전 동의는 이 시점에 철회된다."""
    active = get_active_consent(session_id)
    if active is not None:
        revoke_consent(active.id)

    consent = Consent(
        id=str(uuid4()),
        session_id=session_id,
        scope=scope,
        granted_at=now(),
        revoked_at=None,
    )
    with connect() as conn:
        conn.execute(
            "INSERT INTO consents (id, session_id, scope, granted_at, revoked_at)"
            " VALUES (?, ?, ?, ?, NULL)",
            (
                consent.id,
                consent.session_id,
                json.dumps(scope, ensure_ascii=False),
                consent.granted_at,
            ),
        )

    audit.record(
        session_id=session_id,
        actor="user",  # 승인의 주체는 사용자다
        type=audit.CONSENT_GRANTED,
        detail={
            "consent_id": consent.id,
            "workflow_id": scope.get("workflow_id"),
            "steps": [item.get("step_id") for item in scope.get("steps", [])],
            "fields": {item.get("step_id"): item.get("fields", []) for item in scope.get("steps", [])},
        },
    )
    return consent


def revoke_consent(consent_id: str) -> Consent:
    """동의를 철회한다 (Reversal). 이미 철회된 동의를 다시 철회해도 상태는 그대로다."""
    consent = _get(consent_id)
    if consent is None:
        # 세션을 알 수 없어 감사 기록을 붙일 곳이 없다 — 예외만 올린다
        raise ConsentError("no_consent", f"동의를 찾을 수 없다: {consent_id}")
    if consent.revoked_at is not None:
        return consent

    revoked_at = now()
    with connect() as conn:
        conn.execute("UPDATE consents SET revoked_at = ? WHERE id = ?", (revoked_at, consent_id))

    audit.record(
        session_id=consent.session_id,
        actor="user",
        type=audit.CONSENT_REVOKED,
        detail={"consent_id": consent_id, "steps": [item.get("step_id") for item in consent.scope.get("steps", [])]},
    )
    return Consent(
        id=consent.id,
        session_id=consent.session_id,
        scope=consent.scope,
        granted_at=consent.granted_at,
        revoked_at=revoked_at,
    )


def get_active_consent(session_id: str) -> Consent | None:
    """지금 유효한 동의. 없으면 None."""
    active = [consent for consent in _list(session_id) if consent.revoked_at is None]
    return active[-1] if active else None


def extend_consent(*, session_id: str, step_id: str, fields: list[str]) -> Consent:
    active = get_active_consent(session_id)
    if active is None:
        raise ConsentError("no_consent", "착수 동의가 없다")
    steps = active.scope.get("steps", [])
    scoped = next((item for item in steps if item.get("step_id") == step_id), None)
    if scoped is None:
        raise ConsentError("step_out_of_scope", f"동의 범위에 없는 step이다: {step_id}")
    added = sorted(set(fields) - set(scoped.get("fields", [])))
    scoped["fields"] = sorted(set(scoped.get("fields", [])) | set(fields))
    with connect() as conn:
        conn.execute(
            "UPDATE consents SET scope = ? WHERE id = ?",
            (json.dumps(active.scope, ensure_ascii=False), active.id),
        )
    audit.record(
        session_id=session_id,
        actor="user",
        type=audit.CONSENT_EXTENDED,
        detail={
            "consent_id": active.id,
            "step_id": step_id,
            "agent_id": scoped.get("agent_id"),
            "added_fields": added,
            "purpose": scoped.get("reason", ""),
        },
    )
    return Consent(active.id, active.session_id, active.scope, active.granted_at, None)


def require_consent(*, session_id: str, step_id: str, agent_id: str) -> Consent:
    """이 step을 확정 기관에 위임해도 되는지 확인한다."""

    def deny(code: str, message: str) -> ConsentError:
        audit.record(
            session_id=session_id,
            actor="hub",  # 막은 주체는 허브다
            type=audit.CONSENT_DENIED,
            detail={"code": code, "step_id": step_id, "agent_id": agent_id},
        )
        return ConsentError(code, message)

    consents = _list(session_id)
    if not consents:
        raise deny("no_consent", "착수 동의가 없다")

    consent = get_active_consent(session_id)
    if consent is None:
        # 승인한 적은 있으나 철회됐다 — "없음"과 구분해야 화면이 사실을 말할 수 있다
        raise deny("revoked", "착수 동의가 철회됐다")

    scoped = next(
        (item for item in consent.scope.get("steps", []) if item.get("step_id") == step_id), None
    )
    if scoped is None:
        raise deny("step_out_of_scope", f"동의 범위에 없는 step이다: {step_id}")
    if scoped.get("binding") == "resolved" and scoped.get("agent_id") != agent_id:
        raise deny("agent_mismatch", f"동의한 기관과 실제 기관이 다르다: {agent_id}")
    return consent


def granted_fields(consent: Consent, step_id: str) -> frozenset[str]:
    item = next(
        (item for item in consent.scope.get("steps", []) if item.get("step_id") == step_id), None
    )
    return frozenset(item.get("fields", ())) if item else frozenset()


def _list(session_id: str) -> list[Consent]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM consents WHERE session_id = ? ORDER BY granted_at, id",
            (session_id,),
        ).fetchall()
    return [_to_consent(row) for row in rows]


def _get(consent_id: str) -> Consent | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM consents WHERE id = ?", (consent_id,)).fetchone()
    return _to_consent(row) if row is not None else None


def _to_consent(row) -> Consent:
    return Consent(
        id=row["id"],
        session_id=row["session_id"],
        scope=json.loads(row["scope"]),
        granted_at=row["granted_at"],
        revoked_at=row["revoked_at"],
    )
