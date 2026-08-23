"""전달 필드 최소화(server/orchestrator/minimize.py) 검증 — 보안 4계층 중 통신 계층.

증명 대상은 다섯이다.
(1) 각 에이전트의 범위는 그 에이전트가 실제로 요구하는 항목과 일치한다 — 허브가 넉넉하게
    잡아두면 최소화는 이름만 남는다.
(2) 주민등록번호는 credit-guard 범위에만 있다 (같은 사용자 정보라도 은행에는 나가지 않는다).
(3) 통과 조건은 에이전트 범위와 동의 범위의 교집합이다.
(4) 필터는 입력을 변형하지 않고, 차단이 없으면 감사 로그도 남지 않는다.
(5) 잎 값이 컨테이너면 경로가 범위에 있어도 차단된다 — 범위표의 잎은 전부 스칼라이므로
    컨테이너를 통과시키면 그 안의 내용이 대조 없이 나간다.
"""

import json

import pytest

# 요구 항목은 각 에이전트의 선언에서 가져온다 — 범위표가 조용히 어긋나면 이 테스트가 깨진다
from server.agents.bank_a.agent import REQUIRED_CLAIM_FIELDS
from server.agents.bank_b.agent import FORM_FIELDS, REQUIRED_REQUEST_FIELDS
from server.agents.credit_guard.agent import REQUIRED_FIELDS
from server.agents.fss_relief.agent import REQUIRED_APPLICATION_FIELDS
from server.orchestrator import audit, minimize

SESSION_ID = "s-1"

# 허용된 잎 경로 아래에 숨겨 넣어 보는 값 — 결과에도 감사 로그에도 남으면 안 된다
HIDDEN_RRN = "910417-1234567"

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
    """구술 신청 항목과 허브가 이미 아는 피해 이체 식별자만 전달한다."""
    assert set(minimize.AGENT_FIELD_SCOPES["bank-a"]) == set(REQUIRED_CLAIM_FIELDS) | {
        "damage_transfer.occurred_at",
        "damage_transfer.amount_krw",
    }


def test_damage_transfer_identifiers_are_only_in_bank_a_scope():
    paths = {"damage_transfer.occurred_at", "damage_transfer.amount_krw"}

    assert paths <= minimize.AGENT_FIELD_SCOPES["bank-a"]
    assert all(
        paths.isdisjoint(scope)
        for agent_id, scope in minimize.AGENT_FIELD_SCOPES.items()
        if agent_id != "bank-a"
    )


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


@pytest.mark.parametrize(
    "container",
    [
        [{"resident_registration_number": HIDDEN_RRN}],
        ({"resident_registration_number": HIDDEN_RRN},),
        {HIDDEN_RRN},
    ],
    ids=["list", "tuple", "set"],
)
def test_container_at_an_allowed_leaf_path_is_blocked(container):
    """범위표의 잎은 전부 스칼라다 — 경로가 열려 있어도 컨테이너는 통과하지 못한다."""
    payload = {**BANK_A_PAYLOAD, "damage_detail": container}

    result = minimize.filter_payload(
        payload,
        agent_id="bank-a",
        session_id=SESSION_ID,
        consent_scope=_full_scope("bank-a"),
    )

    assert "damage_detail" not in result
    assert _blocked_events()[0].detail["blocked_fields"] == ["damage_detail"]
    # 나머지 스칼라는 그대로 통과한다 (회귀 방지)
    assert result == {key: value for key, value in BANK_A_PAYLOAD.items() if key != "damage_detail"}
    # 컨테이너 안에 있던 값은 결과 어디에도 없다
    assert HIDDEN_RRN not in json.dumps(result, ensure_ascii=False)


def test_empty_list_is_blocked_too():
    """특례를 만들지 않는다 — 비어 있어도 컨테이너는 컨테이너다."""
    payload = {**BANK_A_PAYLOAD, "damage_detail": []}

    result = minimize.filter_payload(
        payload,
        agent_id="bank-a",
        session_id=SESSION_ID,
        consent_scope=_full_scope("bank-a"),
    )

    assert "damage_detail" not in result
    assert _blocked_events()[0].detail["blocked_fields"] == ["damage_detail"]


def test_container_nested_in_a_listed_section_is_blocked():
    """중첩 구획 안에서도 같은 규칙이다 — 잎이면 경로 깊이와 무관하다."""
    payload = {**BANK_B_PAYLOAD, "officer": {**BANK_B_PAYLOAD["officer"], "contact": [HIDDEN_RRN]}}

    result = minimize.filter_payload(
        payload,
        agent_id="bank-b",
        session_id=SESSION_ID,
        consent_scope=_full_scope("bank-b"),
    )

    assert "contact" not in result["officer"]
    assert _blocked_events()[0].detail["blocked_fields"] == ["officer.contact"]
    assert HIDDEN_RRN not in json.dumps(result, ensure_ascii=False)
