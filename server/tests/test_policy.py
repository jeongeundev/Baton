"""Agent Card의 Baton 데이터 정책을 허브가 검증해 읽는 동작을 증명한다."""

import httpx
import pytest
from a2a.types import AgentSkill
from google.protobuf.json_format import ParseDict

from server.agents.bank_a import agent as bank_a
from server.agents.bank_b import agent as bank_b
from server.agents.common.card import build_agent_card
from server.agents.common.policy import policy_extension
from server.agents.credit_guard import agent as credit_guard
from server.agents.fss_relief import agent as fss_relief
from server.orchestrator.policy import PolicyError, from_json, parse_card_policy, to_json


async def _card(module):
    app = module.create_app(base_url="http://agent.test")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://agent.test") as client:
        response = await client.get("/.well-known/agent-card.json")
    response.raise_for_status()
    from a2a.types import AgentCard

    return ParseDict(response.json(), AgentCard())


def _custom_card(*, skills: list[str], policy_skills: dict, shares: dict | None = None):
    return build_agent_card(
        name="정책 테스트 기관",
        description="정책 검증용",
        base_url="http://agent.test",
        mount_path="/agents/test",
        skills=[AgentSkill(id=skill, name=skill, description="d", tags=["t"]) for skill in skills],
        extensions=[policy_extension(skills=policy_skills, shares=shares)],
    )


def _claim_policy(**overrides):
    value = {
        "requires": ["victim_name"],
        "optional": ["victim_address"],
        "purpose": "피해구제 신청",
    }
    value.update(overrides)
    return value


@pytest.mark.parametrize("module", (bank_a, bank_b, fss_relief, credit_guard))
async def test_parses_each_agent_policy(module):
    policy = parse_card_policy(await _card(module))

    assert policy.skills
    assert all(policy.requires(capability_id) for capability_id in policy.skills)


async def test_reads_declared_requires_optional_and_shares():
    policy = parse_card_policy(await _card(credit_guard))

    assert policy.requires("register_identity_theft_block") == frozenset(
        {"name", "resident_registration_number", "mobile_phone", "phone"}
    )
    assert policy.optional("register_identity_theft_block") == frozenset({"address"})
    assert policy.may_share("registration_number", to_capability="file_relief_claim")


def test_rejects_missing_policy_extension():
    card = build_agent_card(
        name="무정책 기관",
        description="정책 없음",
        base_url="http://agent.test",
        mount_path="/agents/test",
        skills=[AgentSkill(id="file_relief_claim", name="접수", description="d", tags=["t"])],
    )

    with pytest.raises(PolicyError, match="정책") as caught:
        parse_card_policy(card)
    assert caught.value.code == "policy_missing"


@pytest.mark.parametrize(
    ("policy_skills", "expected_code"),
    [
        ({"steal_everything": _claim_policy()}, "unknown_capability"),
        ({"file_relief_claim": _claim_policy(requires=["secret"])}, "field_out_of_vocab"),
        (
            {"file_relief_claim": _claim_policy(optional=["victim_name"])},
            "policy_invalid",
        ),
    ],
)
def test_rejects_invalid_skill_policy(policy_skills, expected_code):
    card = _custom_card(skills=list(policy_skills), policy_skills=policy_skills)

    with pytest.raises(PolicyError) as caught:
        parse_card_policy(card)
    assert caught.value.code == expected_code


def test_rejects_advertised_capability_without_policy():
    card = _custom_card(skills=["file_relief_claim"], policy_skills={})

    with pytest.raises(PolicyError) as caught:
        parse_card_policy(card)
    assert caught.value.code == "policy_missing"


def test_rejects_unknown_share_target():
    card = _custom_card(
        skills=["file_relief_claim"],
        policy_skills={"file_relief_claim": _claim_policy()},
        shares={"fraud_account.account_number": {"to": ["unknown"], "reason": "중계"}},
    )

    with pytest.raises(PolicyError) as caught:
        parse_card_policy(card)
    assert caught.value.code == "policy_invalid"


def test_validates_skill_shape_before_capability_name():
    card = _custom_card(
        skills=["steal_everything"],
        policy_skills={"steal_everything": {"requires": "not-a-list"}},
    )

    with pytest.raises(PolicyError) as caught:
        parse_card_policy(card)
    assert caught.value.code == "policy_invalid"


def test_reports_missing_advertised_policy_before_invalid_shares():
    card = _custom_card(
        skills=["file_relief_claim"],
        policy_skills={},
        shares={"receipt_number": {"to": ["unknown"], "reason": "중계"}},
    )

    with pytest.raises(PolicyError) as caught:
        parse_card_policy(card)
    assert caught.value.code == "policy_missing"


async def test_sharing_is_allowlist_and_defaults_to_denied():
    policy = parse_card_policy(await _card(bank_a))

    assert policy.may_share(
        "fraud_account.account_number", to_capability="suspend_fraud_account"
    )
    assert not policy.may_share(
        "fraud_account.account_number", to_capability="draft_relief_application"
    )
    assert not policy.may_share("victim_name", to_capability="suspend_fraud_account")


async def test_json_round_trip_preserves_policy():
    policy = parse_card_policy(await _card(bank_a))

    assert from_json(to_json(policy)) == policy
