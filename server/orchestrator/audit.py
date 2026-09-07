"""감사 로그 — append-only 기록과 커서 조회 (ADR-005).

전 단계(진단·동의·위임·실행·수신 확인)의 이벤트가 여기 쌓이고, 사용자 보드와 기업 요청함은
같은 스트림을 다른 관점으로 본다 (ADR-011). 수정·삭제 경로는 두지 않는다 —
"누가 내 어떤 정보를 받았는지"의 증거력은 append-only 라는 사실에서만 나온다.
"""

import json
from dataclasses import dataclass

from server.orchestrator.db import connect, now

# 이벤트 종류 — 호출부가 문자열을 직접 쓰면 오타가 조용히 감사 로그를 갈라놓는다
SESSION_STARTED = "session_started"
MYDATA_RECEIVED = "mydata_received"
DIAGNOSED = "diagnosed"
WORK_CREATED = "work_created"
WORK_UPDATED = "work_updated"
AGENT_REGISTERED = "agent_registered"
AGENT_REGISTRATION_REJECTED = "agent_registration_rejected"
ROUTED = "routed"
AGENT_DISCOVERED = "agent_discovered"
DISCOVERY_PENDING = "discovery_pending"
POLICY_BLOCKED = "policy_blocked"
TASK_STATE_CHANGED = "task_state_changed"
INPUT_REQUESTED = "input_requested"
INPUT_REJECTED = "input_rejected"
CONSENT_EXTENDED = "consent_extended"
TASK_RESUMED = "task_resumed"
CONSENT_GRANTED = "consent_granted"
CONSENT_REVOKED = "consent_revoked"
CONSENT_DENIED = "consent_denied"
FIELD_BLOCKED = "field_blocked"
MANDATE_ISSUED = "mandate_issued"
MANDATE_REVOKED = "mandate_revoked"
MANDATE_REJECTED = "mandate_rejected"
DELEGATION_STARTED = "delegation_started"
DELEGATION_SUCCEEDED = "delegation_succeeded"
DELEGATION_FAILED = "delegation_failed"
RELAY_STARTED = "relay_started"
DEADLINE_BASIS_UNREADABLE = "deadline_basis_unreadable"
FLOW_FAILED = "flow_failed"
CONSULT_MATCHED = "consult_matched"
CONSULT_OPENED = "consult_opened"
CONSULT_COMPARED = "consult_compared"


@dataclass(frozen=True)
class AuditEvent:
    id: int
    session_id: str
    occurred_at: str
    actor: str  # "user" | "hub" | "agent:<agent_id>" | "corp"
    type: str
    work_id: str | None
    detail: dict


def record(
    *,
    session_id: str,
    actor: str,
    type: str,
    detail: dict,
    work_id: str | None = None,
) -> AuditEvent:
    """이벤트 1개를 기록하고, 채번된 id 가 채워진 이벤트를 돌려준다."""
    occurred_at = now()
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO audit_events (session_id, occurred_at, actor, type, work_id, detail)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, occurred_at, actor, type, work_id, json.dumps(detail, ensure_ascii=False)),
        )
        event_id = cursor.lastrowid

    return AuditEvent(
        id=event_id,
        session_id=session_id,
        occurred_at=occurred_at,
        actor=actor,
        type=type,
        work_id=work_id,
        detail=detail,
    )


def list_events(*, session_id: str, since_id: int = 0, limit: int = 200) -> list[AuditEvent]:
    """id > since_id 인 이벤트를 오름차순으로 준다 — SSE 가 이 커서를 그대로 쓴다."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_events WHERE session_id = ? AND id > ? ORDER BY id LIMIT ?",
            (session_id, since_id, limit),
        ).fetchall()

    return [_to_event(row) for row in rows]


def list_events_of_type(*, session_id: str, type: str) -> list[AuditEvent]:
    """한 세션의 특정 종류 이벤트 전부 — 요청함·현황은 오래된 위임도 잃으면 안 되므로 상한이 없다."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_events WHERE session_id = ? AND type = ? ORDER BY id",
            (session_id, type),
        ).fetchall()

    return [_to_event(row) for row in rows]


def _to_event(row) -> AuditEvent:
    return AuditEvent(
        id=row["id"],
        session_id=row["session_id"],
        occurred_at=row["occurred_at"],
        actor=row["actor"],
        type=row["type"],
        work_id=row["work_id"],
        detail=json.loads(row["detail"]),
    )
