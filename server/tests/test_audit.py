"""감사 기록 테스트.

증명 대상: 이벤트는 순서를 갖고 쌓이고(SSE 커서), 세션 간에 섞이지 않으며,
detail 은 왕복해도 그대로다. 그리고 수정·삭제 경로가 없다 (append-only, ADR-005).
"""

from datetime import datetime

from server.orchestrator import audit


def test_record_ids_increase():
    first = audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={})
    second = audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={})

    assert second.id > first.id


def test_recorded_fields_are_returned():
    event = audit.record(
        session_id="s-1",
        actor="agent:bank-a",
        type=audit.DELEGATION_SUCCEEDED,
        detail={"receipt_number": "BA-2026-0001"},
        work_id="w-1",
    )

    assert event.session_id == "s-1"
    assert event.actor == "agent:bank-a"
    assert event.type == "delegation_succeeded"
    assert event.work_id == "w-1"
    assert event.detail == {"receipt_number": "BA-2026-0001"}
    assert datetime.fromisoformat(event.occurred_at).tzinfo is not None


def test_work_id_is_optional():
    event = audit.record(session_id="s-1", actor="user", type=audit.CONSENT_GRANTED, detail={})

    assert event.work_id is None
    assert audit.list_events(session_id="s-1")[0].work_id is None


def test_detail_roundtrips_korean_and_nested_dict():
    detail = {
        "선별_사유": "송금 계좌를 관리하는 금융회사",
        "agents": [{"id": "bank-a", "wave": 1}, {"id": "bank-b", "wave": 2}],
        "amount": 4980000,
    }

    audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail=detail)

    assert audit.list_events(session_id="s-1")[0].detail == detail


def test_list_events_is_ordered_by_id():
    for index in range(3):
        audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={"i": index})

    events = audit.list_events(session_id="s-1")

    assert [event.detail["i"] for event in events] == [0, 1, 2]


def test_since_id_cursor_returns_only_later_events():
    first = audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={"i": 0})
    audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={"i": 1})

    events = audit.list_events(session_id="s-1", since_id=first.id)

    assert [event.detail["i"] for event in events] == [1]


def test_sessions_do_not_mix():
    audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={})
    audit.record(session_id="s-2", actor="hub", type=audit.ROUTED, detail={})

    events = audit.list_events(session_id="s-2")

    assert len(events) == 1
    assert events[0].session_id == "s-2"


def test_limit_caps_the_result():
    for _ in range(5):
        audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={})

    assert len(audit.list_events(session_id="s-1", limit=2)) == 2


def test_audit_exposes_no_mutation_api():
    """감사 로그는 append-only 다 — 수정 API 가 있으면 증거력이 사라진다 (ADR-005)."""
    mutators = [
        name
        for name in dir(audit)
        if name.startswith(("update", "delete", "remove", "edit", "clear", "purge"))
    ]

    assert mutators == []
