"""Work — 사용자 보드와 기업 요청함이 함께 보는 단일 데이터 (ADR-011).

세 종류가 같은 테이블에 흐른다: 진단 카드에서 생긴 Work, 에이전트 1곳에 대한 위임 Work,
법정 시한 Work. 상태 전이는 허용 표로만 이뤄지고, 모든 생성·전이는 감사 로그에 남는다 (ADR-005).

시한 계산의 사실 근거는 docs/PROCESS.md 「시한 통합표」다 — 거기 없는 시한은 만들지 않는다.
"""

import json
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from uuid import uuid4

from server.orchestrator import audit
from server.orchestrator.db import connect, now


class WorkStatus(StrEnum):
    DIAGNOSED = "diagnosed"
    IN_PROGRESS = "in_progress"
    AWAITING_APPROVAL = "awaiting_approval"
    AWAITING_INPUT = "awaiting_input"
    FILED = "filed"
    CONFIRMED = "confirmed"
    FAILED = "failed"


# 화면 라벨은 여기 한 곳에만 둔다 — 컴포넌트마다 옮겨 적으면 같은 상태가 화면마다 다른 말이 된다
STATUS_LABELS: dict[WorkStatus, str] = {
    WorkStatus.DIAGNOSED: "진단됨",
    WorkStatus.IN_PROGRESS: "대응중",
    WorkStatus.AWAITING_APPROVAL: "승인대기",
    WorkStatus.AWAITING_INPUT: "추가 확인 대기",
    WorkStatus.FILED: "접수됨",
    WorkStatus.CONFIRMED: "확인됨",
    WorkStatus.FAILED: "실패",
}


class WorkKind(StrEnum):
    DIAGNOSIS = "diagnosis"
    DELEGATION = "delegation"
    DEADLINE = "deadline"
    POLICE_REPORT = "police_report"


# 정상 경로는 진단됨→대응중→승인대기→접수됨→확인됨이고, FAILED 는 그 밖의 종착 상태다 —
# 위임이 실패한 Work 를 "대응중"으로 남겨두면 화면이 사실과 달라진다.
# 자기 자신으로의 전이는 없다: 같은 상태를 다시 쓰면 감사 로그에 의미 없는 전이가 쌓인다.
ALLOWED_TRANSITIONS: dict[WorkStatus, frozenset[WorkStatus]] = {
    WorkStatus.DIAGNOSED: frozenset({WorkStatus.IN_PROGRESS, WorkStatus.FAILED}),
    WorkStatus.IN_PROGRESS: frozenset(
        {WorkStatus.AWAITING_APPROVAL, WorkStatus.AWAITING_INPUT, WorkStatus.FILED, WorkStatus.FAILED}
    ),
    WorkStatus.AWAITING_APPROVAL: frozenset(
        {WorkStatus.IN_PROGRESS, WorkStatus.FILED, WorkStatus.FAILED}
    ),
    WorkStatus.AWAITING_INPUT: frozenset(
        {WorkStatus.IN_PROGRESS, WorkStatus.FILED, WorkStatus.FAILED}
    ),
    WorkStatus.FILED: frozenset({WorkStatus.CONFIRMED, WorkStatus.FAILED}),
    WorkStatus.CONFIRMED: frozenset(),
    WorkStatus.FAILED: frozenset(),
}

# kind 마다 시작 상태가 정해져 있다 — 위임 Work 가 "진단됨"으로 시작하면 보드가 사실과 달라진다
INITIAL_STATUS: dict[WorkKind, WorkStatus] = {
    WorkKind.DIAGNOSIS: WorkStatus.DIAGNOSED,
    WorkKind.DELEGATION: WorkStatus.IN_PROGRESS,
    WorkKind.DEADLINE: WorkStatus.IN_PROGRESS,
    WorkKind.POLICE_REPORT: WorkStatus.IN_PROGRESS,
}


class InvalidTransition(Exception):
    """허용 표에 없는 상태 전이."""


@dataclass(frozen=True)
class Work:
    id: str
    session_id: str
    kind: WorkKind
    title: str
    status: WorkStatus
    agent_id: str | None
    due_at: str | None
    detail: dict
    created_at: str
    updated_at: str
    workflow_id: str | None = None


def create_work(
    *,
    session_id: str,
    kind: WorkKind,
    title: str,
    status: WorkStatus,
    detail: dict,
    agent_id: str | None = None,
    due_at: str | None = None,
    workflow_id: str | None = None,
) -> Work:
    if status is not INITIAL_STATUS[kind]:
        raise ValueError(f"{kind} 의 시작 상태는 {INITIAL_STATUS[kind]} 다 (요청: {status})")

    created_at = now()
    work = Work(
        id=uuid4().hex,
        session_id=session_id,
        kind=kind,
        title=title,
        status=status,
        agent_id=agent_id,
        due_at=due_at,
        detail=detail,
        created_at=created_at,
        updated_at=created_at,
        workflow_id=workflow_id,
    )

    with connect() as conn:
        conn.execute(
            "INSERT INTO works (id, session_id, kind, title, status, agent_id, due_at, detail,"
            " created_at, updated_at, workflow_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                work.id,
                work.session_id,
                work.kind,
                work.title,
                work.status,
                work.agent_id,
                work.due_at,
                json.dumps(work.detail, ensure_ascii=False),
                work.created_at,
                work.updated_at,
                work.workflow_id,
            ),
        )

    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.WORK_CREATED,
        detail={"kind": str(kind), "title": title, "status": str(status)},
        work_id=work.id,
    )
    return work


def transition(work_id: str, to_status: WorkStatus, *, detail_patch: dict | None = None) -> Work:
    """상태를 옮기고 detail 을 얕게 병합한다. 표에 없는 전이는 InvalidTransition 이다."""
    current = get_work(work_id)
    if current is None:
        raise KeyError(work_id)

    if to_status not in ALLOWED_TRANSITIONS[current.status]:
        raise InvalidTransition(f"{current.status} → {to_status} 는 허용되지 않는다")

    detail = {**current.detail, **(detail_patch or {})}
    updated_at = now()

    with connect() as conn:
        conn.execute(
            "UPDATE works SET status = ?, detail = ?, updated_at = ? WHERE id = ?",
            (to_status, json.dumps(detail, ensure_ascii=False), updated_at, work_id),
        )

    audit.record(
        session_id=current.session_id,
        actor="hub",
        type=audit.WORK_UPDATED,
        detail={"from": str(current.status), "to": str(to_status)},
        work_id=work_id,
    )

    return Work(
        id=current.id,
        session_id=current.session_id,
        kind=current.kind,
        title=current.title,
        status=to_status,
        agent_id=current.agent_id,
        due_at=current.due_at,
        detail=detail,
        created_at=current.created_at,
        updated_at=updated_at,
        workflow_id=current.workflow_id,
    )


def get_work(work_id: str) -> Work | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM works WHERE id = ?", (work_id,)).fetchone()
    return _to_work(row) if row else None


def list_works(session_id: str) -> list[Work]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM works WHERE session_id = ? ORDER BY created_at, rowid",
            (session_id,),
        ).fetchall()
    return [_to_work(row) for row in rows]


def _to_work(row) -> Work:
    return Work(
        id=row["id"],
        session_id=row["session_id"],
        kind=WorkKind(row["kind"]),
        title=row["title"],
        status=WorkStatus(row["status"]),
        agent_id=row["agent_id"],
        due_at=row["due_at"],
        detail=json.loads(row["detail"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        workflow_id=row["workflow_id"],
    )


def add_business_days(start: date, days: int) -> date:
    """초일 불산입(민법 제157조 본문) — 기산일 다음날부터 센다. 토·일은 세지 않는다.

    공휴일은 반영하지 않는다. 심사 기간의 공휴일까지 맞추려면 외부 데이터가 필요한데,
    그 정확성을 보장하지 못하면서 의존성만 늘어난다 — 대신 시한 Work 의 detail 에
    holidays_considered=False 로 근사임을 드러낸다.
    """
    if days < 1:
        raise ValueError(f"영업일 수는 1 이상이어야 한다 (요청: {days})")

    current = start
    remaining = days
    while remaining:
        current += timedelta(days=1)
        if current.weekday() < 5:
            remaining -= 1
    return current


@dataclass(frozen=True)
class DeadlineSpec:
    id: str
    title: str
    days: int
    unit: str
    basis: str
    legal_basis: str
    required_attachment: str | None


# docs/PROCESS.md 「시한 통합표」에서 사용자 보드의 "남은 항목"이 되는 것은 T1 뿐이다.
# T3(은행 간 지급정지 요청서류 제출)는 금융회사끼리의 의무라 사용자가 할 일이 아니다.
DEADLINE_SPECS: dict[str, DeadlineSpec] = {
    "T1": DeadlineSpec(
        id="T1",
        title="피해구제 서면 서류 제출",
        days=3,
        unit="business_days",
        basis="피해구제를 신청한 날",
        legal_basis="시행령 제3조제2항 후단",
        required_attachment="피해자의 신분증 사본 1부",
    ),
}


def create_deadline_work(
    *,
    session_id: str,
    spec_id: str,
    basis_date: date,
    detail_extra: dict | None = None,
) -> Work:
    """법정 시한 Work 를 만든다. basis_date 는 접수한 은행이 주는 기산일이다 (ADR-009)."""
    spec = DEADLINE_SPECS[spec_id]
    detail = {
        "spec_id": spec.id,
        "basis": spec.basis,
        "basis_date": basis_date.isoformat(),
        "days": spec.days,
        "unit": spec.unit,
        "legal_basis": spec.legal_basis,
        "required_attachment": spec.required_attachment,
        "holidays_considered": False,  # 화면에 그대로 나간다 — 계산이 근사임을 숨기지 않는다
        **(detail_extra or {}),
    }

    return create_work(
        session_id=session_id,
        kind=WorkKind.DEADLINE,
        title=spec.title,
        status=INITIAL_STATUS[WorkKind.DEADLINE],
        detail=detail,
        # 다른 시각 컬럼과 달리 날짜 단위다 — 법정 시한은 시분초를 갖지 않는다
        due_at=add_business_days(basis_date, spec.days).isoformat(),
    )
