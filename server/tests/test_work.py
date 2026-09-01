"""Work 상태 전이·시한 계산 테스트.

증명 대상: 상태는 허용 표대로만 움직이고, kind 마다 시작 상태가 강제되며,
법정 시한은 docs/PROCESS.md 시한 통합표의 값(T1: 신청일부터 3영업일)으로 계산되고
공휴일 미반영이라는 사실이 데이터에 남는다.
"""

from datetime import date

import pytest

from server.orchestrator import audit, work
from server.orchestrator.work import (
    InvalidTransition,
    WorkKind,
    WorkStatus,
)


def _delegation(session_id: str = "s-1") -> work.Work:
    return work.create_work(
        session_id=session_id,
        kind=WorkKind.DELEGATION,
        title="은행A 피해구제 신청 접수",
        status=WorkStatus.IN_PROGRESS,
        detail={"agent_id": "bank-a"},
        agent_id="bank-a",
    )


# --- 상태 전이 ---------------------------------------------------------------


def test_allowed_transition_moves_status():
    created = _delegation()

    moved = work.transition(created.id, WorkStatus.FILED)

    assert moved.status is WorkStatus.FILED
    assert work.get_work(created.id).status is WorkStatus.FILED


def test_input_required_lifecycle_is_allowed_but_not_confirmed_directly():
    created = _delegation()
    waiting = work.transition(created.id, WorkStatus.AWAITING_INPUT)
    assert waiting.status is WorkStatus.AWAITING_INPUT
    with pytest.raises(InvalidTransition):
        work.transition(created.id, WorkStatus.CONFIRMED)
    assert work.transition(created.id, WorkStatus.FILED).status is WorkStatus.FILED


def test_full_happy_path_is_allowed():
    diagnosis = work.create_work(
        session_id="s-1",
        kind=WorkKind.DIAGNOSIS,
        title="이상거래 의심",
        status=WorkStatus.DIAGNOSED,
        detail={},
    )

    for to_status in (
        WorkStatus.IN_PROGRESS,
        WorkStatus.AWAITING_APPROVAL,
        WorkStatus.FILED,
        WorkStatus.CONFIRMED,
    ):
        work.transition(diagnosis.id, to_status)

    assert work.get_work(diagnosis.id).status is WorkStatus.CONFIRMED


def test_backward_transition_is_rejected():
    created = _delegation()
    work.transition(created.id, WorkStatus.FILED)

    with pytest.raises(InvalidTransition):
        work.transition(created.id, WorkStatus.IN_PROGRESS)


def test_self_transition_is_rejected():
    created = _delegation()

    with pytest.raises(InvalidTransition):
        work.transition(created.id, WorkStatus.IN_PROGRESS)


def test_terminal_states_have_no_exit():
    """CONFIRMED·FAILED 는 종착이다 — 여기서 나가면 보드가 사실과 달라진다."""
    assert work.ALLOWED_TRANSITIONS[WorkStatus.CONFIRMED] == frozenset()
    assert work.ALLOWED_TRANSITIONS[WorkStatus.FAILED] == frozenset()

    failed = _delegation()
    work.transition(failed.id, WorkStatus.FAILED)

    with pytest.raises(InvalidTransition):
        work.transition(failed.id, WorkStatus.CONFIRMED)


def test_failed_transition_leaves_status_unchanged():
    created = _delegation()

    with pytest.raises(InvalidTransition):
        work.transition(created.id, WorkStatus.CONFIRMED)

    assert work.get_work(created.id).status is WorkStatus.IN_PROGRESS


def test_status_labels_cover_every_status():
    assert set(work.STATUS_LABELS) == set(WorkStatus)


# --- kind 별 초기 상태 --------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "status"),
    [
        (WorkKind.DIAGNOSIS, WorkStatus.DIAGNOSED),
        (WorkKind.DELEGATION, WorkStatus.IN_PROGRESS),
        (WorkKind.DEADLINE, WorkStatus.IN_PROGRESS),
        (WorkKind.POLICE_REPORT, WorkStatus.IN_PROGRESS),
    ],
)
def test_initial_status_is_accepted(kind, status):
    created = work.create_work(
        session_id="s-1", kind=kind, title="t", status=status, detail={}
    )

    assert created.status is status


@pytest.mark.parametrize(
    ("kind", "status"),
    [
        (WorkKind.DIAGNOSIS, WorkStatus.IN_PROGRESS),
        (WorkKind.DELEGATION, WorkStatus.DIAGNOSED),
        (WorkKind.DEADLINE, WorkStatus.FILED),
        (WorkKind.POLICE_REPORT, WorkStatus.DIAGNOSED),
    ],
)
def test_wrong_initial_status_is_rejected(kind, status):
    with pytest.raises(ValueError):
        work.create_work(session_id="s-1", kind=kind, title="t", status=status, detail={})


# --- detail 병합 -------------------------------------------------------------


def test_detail_patch_merges_without_dropping_existing_keys():
    created = work.create_work(
        session_id="s-1",
        kind=WorkKind.DELEGATION,
        title="은행A 피해구제 신청 접수",
        status=WorkStatus.IN_PROGRESS,
        detail={"agent_id": "bank-a", "reason": "송금 계좌를 관리하는 금융회사"},
        agent_id="bank-a",
    )

    moved = work.transition(
        created.id, WorkStatus.FILED, detail_patch={"receipt_number": "BA-2026-0001"}
    )

    assert moved.detail == {
        "agent_id": "bank-a",
        "reason": "송금 계좌를 관리하는 금융회사",
        "receipt_number": "BA-2026-0001",
    }


def test_detail_patch_overwrites_the_same_key():
    created = _delegation()

    moved = work.transition(created.id, WorkStatus.FILED, detail_patch={"agent_id": "bank-b"})

    assert moved.detail["agent_id"] == "bank-b"


# --- 조회 --------------------------------------------------------------------


def test_get_work_returns_none_for_unknown_id():
    assert work.get_work("nope") is None


def test_list_works_is_ordered_by_created_at():
    first = _delegation()
    second = _delegation()

    assert [item.id for item in work.list_works("s-1")] == [first.id, second.id]


def test_other_sessions_do_not_leak_into_list_works():
    mine = _delegation("s-1")
    _delegation("s-2")

    works = work.list_works("s-1")

    assert [item.id for item in works] == [mine.id]


def test_work_roundtrips_through_sqlite():
    created = work.create_work(
        session_id="s-1",
        kind=WorkKind.DELEGATION,
        title="은행B 사기계좌 지급정지",
        status=WorkStatus.IN_PROGRESS,
        detail={"요청_주체": "은행A", "wave": 2},
        agent_id="bank-b",
        due_at=None,
    )

    loaded = work.get_work(created.id)

    assert loaded == created
    assert loaded.kind is WorkKind.DELEGATION
    assert loaded.detail == {"요청_주체": "은행A", "wave": 2}


# --- 감사 로그 ---------------------------------------------------------------


def test_create_work_records_audit_event():
    created = _delegation()

    events = audit.list_events(session_id="s-1")

    assert [event.type for event in events] == [audit.WORK_CREATED]
    assert events[0].work_id == created.id
    assert events[0].detail["kind"] == "delegation"
    assert events[0].detail["status"] == "in_progress"


def test_transition_records_from_and_to():
    created = _delegation()

    work.transition(created.id, WorkStatus.FILED)

    updated = [e for e in audit.list_events(session_id="s-1") if e.type == audit.WORK_UPDATED]
    assert len(updated) == 1
    assert updated[0].work_id == created.id
    assert updated[0].detail == {"from": "in_progress", "to": "filed"}


def test_rejected_transition_records_nothing():
    created = _delegation()

    with pytest.raises(InvalidTransition):
        work.transition(created.id, WorkStatus.CONFIRMED)

    assert [e.type for e in audit.list_events(session_id="s-1")] == [audit.WORK_CREATED]


# --- 영업일 계산 -------------------------------------------------------------


def test_business_days_skip_the_weekend_from_friday():
    # 2026-08-21(금) 기산 + 3영업일 → 월·화·수 → 2026-08-26(수)
    assert work.add_business_days(date(2026, 8, 21), 3) == date(2026, 8, 26)


def test_business_days_skip_the_weekend_from_wednesday():
    # 2026-08-19(수) 기산 + 3영업일 → 목·금·(주말 건너뜀)·월 → 2026-08-24(월)
    assert work.add_business_days(date(2026, 8, 19), 3) == date(2026, 8, 24)


def test_first_day_is_not_counted():
    """초일 불산입 — 기산일 다음날부터 센다 (민법 제157조 본문)."""
    assert work.add_business_days(date(2026, 8, 19), 1) == date(2026, 8, 20)


def test_saturday_basis_starts_counting_on_monday():
    # 2026-08-22(토) 기산 + 1영업일 → 2026-08-24(월)
    assert work.add_business_days(date(2026, 8, 22), 1) == date(2026, 8, 24)


# --- 시한 Work ---------------------------------------------------------------


def test_deadline_specs_match_process_md_t1():
    """PROCESS.md 시한 통합표 T1 과 한 글자도 달라선 안 된다."""
    spec = work.DEADLINE_SPECS["T1"]

    assert spec.title == "피해구제 서면 서류 제출"
    assert spec.days == 3
    assert spec.unit == "business_days"
    assert spec.basis == "피해구제를 신청한 날"
    assert spec.legal_basis == "시행령 제3조제2항 후단"
    assert spec.required_attachment == "피해자의 신분증 사본 1부"


def test_only_t1_is_a_user_deadline():
    """T3 는 금융회사끼리의 의무다 — 사용자 보드의 '남은 항목'이 아니다."""
    assert set(work.DEADLINE_SPECS) == {"T1"}


def test_create_deadline_work_sets_due_date_and_detail():
    created = work.create_deadline_work(
        session_id="s-1", spec_id="T1", basis_date=date(2026, 8, 21)
    )

    assert created.kind is WorkKind.DEADLINE
    assert created.status is WorkStatus.IN_PROGRESS
    assert created.title == "피해구제 서면 서류 제출"
    assert created.due_at == "2026-08-26"  # 날짜 단위 — 다른 시각 컬럼과 다르다
    assert created.detail == {
        "spec_id": "T1",
        "basis": "피해구제를 신청한 날",
        "basis_date": "2026-08-21",
        "days": 3,
        "unit": "business_days",
        "legal_basis": "시행령 제3조제2항 후단",
        "required_attachment": "피해자의 신분증 사본 1부",
        "holidays_considered": False,
    }


def test_deadline_work_admits_holidays_are_not_considered():
    """근사임을 숨기지 않는 것이 PROCESS.md 의 기조다 — 이 값은 화면에 그대로 나간다."""
    created = work.create_deadline_work(
        session_id="s-1", spec_id="T1", basis_date=date(2026, 8, 21)
    )

    assert created.detail["holidays_considered"] is False


def test_detail_extra_is_merged_into_deadline_detail():
    created = work.create_deadline_work(
        session_id="s-1",
        spec_id="T1",
        basis_date=date(2026, 8, 21),
        detail_extra={"receipt_number": "BA-2026-0001"},
    )

    assert created.detail["receipt_number"] == "BA-2026-0001"
    assert created.detail["spec_id"] == "T1"


def test_create_deadline_work_records_audit_event():
    created = work.create_deadline_work(
        session_id="s-1", spec_id="T1", basis_date=date(2026, 8, 21)
    )

    events = audit.list_events(session_id="s-1")

    assert [event.type for event in events] == [audit.WORK_CREATED]
    assert events[0].work_id == created.id
    assert events[0].detail["kind"] == "deadline"
