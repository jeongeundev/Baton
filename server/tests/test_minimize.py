"""전달 필드 최소화(server/orchestrator/minimize.py) 검증 — 보안 4계층 중 통신 계층.

증명 대상은 넷이다.
(1) 각 에이전트의 범위는 그 에이전트가 실제로 요구하는 항목과 일치한다 — 허브가 넉넉하게
    잡아두면 최소화는 이름만 남는다.
(2) 주민등록번호는 credit-guard 범위에만 있다 (같은 사용자 정보라도 은행에는 나가지 않는다).
(3) 통과 조건은 에이전트 범위와 동의 범위의 교집합이다.
(4) 필터는 입력을 변형하지 않고, 차단이 없으면 감사 로그도 남지 않는다.
"""

# 요구 항목은 각 에이전트의 선언에서 가져온다 — 범위표가 조용히 어긋나면 이 테스트가 깨진다
from server.agents.bank_a.agent import REQUIRED_CLAIM_FIELDS
from server.agents.bank_b.agent import FORM_FIELDS, REQUIRED_REQUEST_FIELDS
from server.agents.credit_guard.agent import REQUIRED_FIELDS
from server.agents.fss_relief.agent import REQUIRED_APPLICATION_FIELDS
from server.orchestrator import audit, minimize

SESSION_ID = "s-1"

BANK_A_PAYLOAD = {
    "victim_name": "김도현",
    "victim_birth_date": "1991-04-17",
    "victim_contact": "010-2345-6789",
    "victim_address": "서울시 마포구 …",
    "damage_detail": "2026-08-21 14:02 498만원 이체",
    "claim_reason": "전기통신금융사기 피해다",
}

BANK_B_PAYLOAD = {
    "requester_institution": "은행A",
    "requester_receipt_number": "BANKA-20260821-0001",
    "target_account": {"bank": "은행B", "account_number": "302-9911-224466"},
    "request_reason": "피해금이 입금된 계좌다",
    "victim": {"name": "김도현", "birth_date": "1991-04-17", "contact": "010-2345-6789"},
    "officer": {"name": "이수민", "position": "과장", "contact": "02-1234-5678"},
    "deposit": {"occurred_at": "2026-08-21T14:02:00+09:00", "amount_krw": 4980000},
}


def _prefixes(agent_id: str) -> set[str]:
    return {path.split(".", 1)[0] for path in minimize.AGENT_FIELD_SCOPES[agent_id]}


def _full_scope(agent_id: str) -> dict:
    return {
        "agents": [agent_id],
        "fields": {agent_id: sorted(minimize.AGENT_FIELD_SCOPES[agent_id])},
    }


def _blocked_events() -> list[audit.AuditEvent]:
    return [
        event
        for event in audit.list_events(session_id=SESSION_ID)
        if event.type == audit.FIELD_BLOCKED
    ]


def test_bank_a_scope_is_exactly_the_verbal_claim_fields():
    """시행령 제3조제2항 전단이 확인하라고 정한 항목 — 그 이상도 이하도 아니다."""
    assert set(minimize.AGENT_FIELD_SCOPES["bank-a"]) == set(REQUIRED_CLAIM_FIELDS)


def test_bank_b_scope_covers_the_form_sections_and_the_relayed_receipt_number():
    """별지 제2호서식 구획 + 은행A 접수번호(허브 중계, ADR-014)까지가 범위다."""
    assert _prefixes("bank-b") == (
        set(REQUIRED_REQUEST_FIELDS) | set(FORM_FIELDS) | {"requester_receipt_number"}
    )


def test_fss_relief_scope_matches_the_declared_form_sections():
    assert _prefixes("fss-relief") == set(REQUIRED_APPLICATION_FIELDS)


def test_credit_guard_scope_is_exactly_its_required_fields():
    assert set(minimize.AGENT_FIELD_SCOPES["credit-guard"]) == {
        rule["field"] for rule in REQUIRED_FIELDS
    }


def test_resident_registration_number_is_only_in_credit_guard_scope():
    """고유식별정보를 요구하는 곳은 명의도용 차단 등록뿐이다 (pd.fss.or.kr 유의사항)."""
    holders = [
        agent_id
        for agent_id, scope in minimize.AGENT_FIELD_SCOPES.items()
        if "resident_registration_number" in scope
    ]
    assert holders == ["credit-guard"]


def test_payload_within_both_scopes_passes_untouched():
    result = minimize.filter_payload(
        BANK_A_PAYLOAD,
        agent_id="bank-a",
        session_id=SESSION_ID,
        consent_scope=_full_scope("bank-a"),
    )

    assert result == BANK_A_PAYLOAD
    assert result is not BANK_A_PAYLOAD


def test_nested_form_sections_pass_field_by_field():
    result = minimize.filter_payload(
        BANK_B_PAYLOAD,
        agent_id="bank-b",
        session_id=SESSION_ID,
        consent_scope=_full_scope("bank-b"),
    )

    assert result == BANK_B_PAYLOAD


def test_unlisted_subfield_of_a_listed_section_is_blocked():
    """구획이 열려 있어도 서식에 없는 하위 필드는 통과하지 못한다."""
    victim = {**BANK_B_PAYLOAD["victim"], "email": "kim@example.com"}
    payload = {**BANK_B_PAYLOAD, "victim": victim}

    result = minimize.filter_payload(
        payload,
        agent_id="bank-b",
        session_id=SESSION_ID,
        consent_scope=_full_scope("bank-b"),
    )

    assert "email" not in result["victim"]
    assert _blocked_events()[0].detail["blocked_fields"] == ["victim.email"]


def test_filter_does_not_mutate_the_input():
    payload = {**BANK_A_PAYLOAD, "resident_registration_number": "910417-1234567"}
    before = {**payload}

    minimize.filter_payload(
        payload,
        agent_id="bank-a",
        session_id=SESSION_ID,
        consent_scope=_full_scope("bank-a"),
    )

    assert payload == before


def test_nothing_blocked_leaves_no_audit_noise():
    minimize.filter_payload(
        BANK_A_PAYLOAD,
        agent_id="bank-a",
        session_id=SESSION_ID,
        consent_scope=_full_scope("bank-a"),
    )

    assert _blocked_events() == []
