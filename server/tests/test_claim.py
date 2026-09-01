"""저장된 사실만으로 기관별 신청 payload를 조립한다."""

import pytest

from server.agents.bank_a.agent import REQUIRED_CLAIM_FIELDS
from server.agents.bank_b.agent import REQUIRED_REQUEST_FIELDS
from server.agents.credit_guard.agent import REQUIRED_FIELDS
from server.agents.fss_relief.agent import REQUIRED_APPLICATION_FIELDS
from server.orchestrator import claim, minimize, profile, work
from server.orchestrator.a2a_client import AgentReply
from server.orchestrator.dispatch import build_bank_b_payload
from server.orchestrator.policy import AgentPolicy
from server.orchestrator.registry import RegisteredAgent
from server.orchestrator.routing import PLAYBOOKS, Selection
from server.orchestrator.work import WorkKind, WorkStatus

SESSION_ID = "s-claim"
OCCURRED_AT = "2026-08-23T14:02:00"
AMOUNT_KRW = 4_980_000

HOLDER = {
    "name": "김도현",
    "birth_date": "1991-04-17",
    "address": "서울특별시 강남구 테헤란로 1",
    "phone": "02-3456-7890",
    "mobile": "010-2345-6789",
    "email": "dohyun@example.test",
    "resident_registration_number": "910417-1234567",
}

STORED_PROFILE = {
    "org_code": "B010000001",
    "institution_name": "은행A",
    "holder": HOLDER,
    "accounts": [
        {
            "account_num": "110-2345-678901",
            "prod_name": "입출금통장",
            "account_type": "1000",
            "account_status": "01",
            "seqno": "1",
        }
    ],
    "primary_account_num": "110-2345-678901",
    "transactions": [],
    "period": {"from_date": "20260525", "to_date": "20260823"},
    "fetched_at": "2026-08-23T14:10:00+09:00",
}

CARD = {
    "suspicious": True,
    "transaction": {
        "occurred_at": OCCURRED_AT,
        "amount_krw": AMOUNT_KRW,
        "channel": "인터넷뱅킹",
        "counterparty_masked": "박*훈",
    },
    "signals": [],
    "baseline": {},
    "confidence": "high",
    "summary": "⚠ 이상거래 의심",
}


def _selection(agent_id: str) -> Selection:
    rule = next(rule for rule in PLAYBOOKS["fraud_emergency"] if rule.agent_id == agent_id)
    return Selection(
        agent_id=rule.agent_id,
        skill_id=rule.skill_id,
        reason=rule.reason,
        depends_on=rule.depends_on,
        structured_only=rule.structured_only,
        agent=RegisteredAgent(
            id=agent_id,
            name=agent_id,
            card_url=f"http://test/agents/{agent_id}",
            rpc_url=f"http://test/agents/{agent_id}",
            skills=[{"id": rule.skill_id}],
            institution="은행A" if agent_id == "bank-a" else agent_id,
            registered_at="2026-08-23T14:00:00+09:00",
            registered_by="test",
            policy=AgentPolicy(skills={}, shares={}),
        ),
    )


@pytest.fixture
def saved_claim() -> None:
    profile.save_profile(SESSION_ID, STORED_PROFILE)
    work.create_work(
        session_id=SESSION_ID,
        kind=WorkKind.DIAGNOSIS,
        title=CARD["summary"],
        status=WorkStatus.DIAGNOSED,
        detail=CARD,
    )


def test_builds_bank_a_claim_from_the_stored_profile_and_diagnosis(saved_claim):
    payload = claim.build_payloads(
        session_id=SESSION_ID,
        selections=[_selection("bank-a")],
        fraud_type="prosecutor_impersonation",
    )["bank-a"]

    assert payload["victim_name"] == HOLDER["name"]
    assert payload["damage_transfer"] == {
        "occurred_at": OCCURRED_AT,
        "amount_krw": AMOUNT_KRW,
    }
    assert "498만원" in payload["damage_detail"]
    assert set(REQUIRED_CLAIM_FIELDS) <= payload.keys()


@pytest.fixture
def all_payloads(saved_claim) -> dict[str, dict]:
    return claim.build_payloads(
        session_id=SESSION_ID,
        selections=[_selection(rule.agent_id) for rule in PLAYBOOKS["fraud_emergency"]],
        fraud_type="prosecutor_impersonation",
    )


@pytest.mark.parametrize("agent_id", ["bank-a", "bank-b", "fss-relief", "credit-guard"])
def test_every_payload_leaf_is_inside_the_agent_scope(all_payloads, agent_id):
    paths = {path for path, _ in minimize.leaves(all_payloads[agent_id])}

    assert paths <= minimize.AGENT_FIELD_SCOPES[agent_id]


def test_payloads_include_each_agent_requirement_that_the_hub_can_know(all_payloads):
    assert set(REQUIRED_CLAIM_FIELDS) <= all_payloads["bank-a"].keys()
    assert {rule["field"] for rule in REQUIRED_FIELDS} <= all_payloads["credit-guard"].keys()

    # fraud_account는 은행A 응답 뒤에만 알 수 있으므로 같은 웨이브의 초안에서는 비운다.
    fss_known_sections = set(REQUIRED_APPLICATION_FIELDS) - {"fraud_account"}
    assert fss_known_sections <= all_payloads["fss-relief"].keys()

    relayed = build_bank_b_payload(
        base_payload=all_payloads["bank-b"],
        bank_a_institution="은행A",
        bank_a_reply=AgentReply(
            agent_id="bank-a",
            skill_id="file_relief_claim",
            status="ok",
            data={
                "accepted": True,
                "receipt_number": "BANKA-1",
                "fraud_account": {
                    "matched": True,
                    "bank": "은행B",
                    "account_number": "302-9911-224466",
                },
            },
            elapsed_ms=1,
        ),
    )
    assert relayed is not None
    assert set(REQUIRED_REQUEST_FIELDS) <= relayed.keys()


def test_bank_b_omits_values_unknown_to_the_hub(all_payloads):
    assert "target_account" not in all_payloads["bank-b"]
    assert "officer" not in all_payloads["bank-b"]


def test_fss_draft_omits_the_fraud_account_unknown_in_wave_one(all_payloads):
    assert "fraud_account" not in all_payloads["fss-relief"]


def test_credit_guard_receives_the_literal_profile_values(all_payloads):
    assert all_payloads["credit-guard"] == {
        "name": HOLDER["name"],
        "resident_registration_number": HOLDER["resident_registration_number"],
        "mobile_phone": HOLDER["mobile"],
        "phone": HOLDER["phone"],
    }


def test_no_payload_contains_a_police_report_number(all_payloads):
    paths = {
        path
        for payload in all_payloads.values()
        for path, _ in minimize.leaves(payload)
    }
    assert not any("police" in path or "report_number" in path for path in paths)


def test_only_selected_agents_receive_payloads(saved_claim):
    payloads = claim.build_payloads(
        session_id=SESSION_ID,
        selections=[_selection("credit-guard")],
        fraud_type="prosecutor_impersonation",
    )

    assert payloads.keys() == {"credit-guard"}


def test_unknown_fraud_type_is_rejected_before_building(saved_claim):
    with pytest.raises(ValueError, match="알 수 없는 사기 유형"):
        claim.build_payloads(
            session_id=SESSION_ID,
            selections=[_selection("bank-a")],
            fraud_type="unknown",
        )


def test_missing_profile_is_rejected():
    with pytest.raises(ValueError, match="프로필이 없다"):
        claim.build_payloads(
            session_id="missing",
            selections=[_selection("bank-a")],
            fraud_type="prosecutor_impersonation",
        )


def test_a_selection_with_the_wrong_skill_is_rejected(saved_claim):
    selection = _selection("bank-a")
    wrong_skill = Selection(
        agent_id=selection.agent_id,
        skill_id="check_suspicious_transfer",
        reason=selection.reason,
        depends_on=selection.depends_on,
        structured_only=selection.structured_only,
        agent=selection.agent,
    )

    with pytest.raises(ValueError, match="지원하지 않는 위임 선택"):
        claim.build_payloads(
            session_id=SESSION_ID,
            selections=[wrong_skill],
            fraud_type="prosecutor_impersonation",
        )


def test_an_unknown_selected_agent_is_rejected(saved_claim):
    selection = _selection("bank-a")
    unknown = Selection(
        agent_id="unknown",
        skill_id=selection.skill_id,
        reason=selection.reason,
        depends_on=selection.depends_on,
        structured_only=selection.structured_only,
        agent=selection.agent,
    )

    with pytest.raises(ValueError, match="지원하지 않는 위임 선택"):
        claim.build_payloads(
            session_id=SESSION_ID,
            selections=[unknown],
            fraud_type="prosecutor_impersonation",
        )


def test_every_playbook_rule_has_a_payload_builder():
    """플레이북에 기관을 추가하고 조립을 빠뜨리면 위임 실행 전체가 죽는다 — 여기서 먼저 깨진다."""
    for situation, rules in PLAYBOOKS.items():
        for rule in rules:
            assert (rule.agent_id, rule.skill_id) in claim.SUPPORTED_DELEGATIONS, (
                f"{situation} 의 {rule.agent_id}/{rule.skill_id} payload 조립이 없다"
            )
