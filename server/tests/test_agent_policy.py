"""Agent Card의 Baton 데이터 정책 확장 선언을 검증한다."""

import httpx
import pytest
from a2a.extensions.common import find_extension_by_uri
from a2a.types import AgentCard
from google.protobuf.json_format import MessageToDict, ParseDict

from server.agents.bank_a import agent as bank_a
from server.agents.bank_b import agent as bank_b
from server.agents.common.card import build_agent_card
from server.agents.common.policy import POLICY_EXTENSION_URI
from server.agents.credit_guard import agent as credit_guard
from server.agents.fss_relief import agent as fss_relief
from server.orchestrator import capabilities
from server.tests.dummy_agent import DUMMY_SKILLS

AGENTS = (bank_a, bank_b, fss_relief, credit_guard)


async def _card(module) -> AgentCard:
    app = module.create_app(base_url="http://agent.test")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://agent.test") as client:
        response = await client.get("/.well-known/agent-card.json")
    response.raise_for_status()
    return ParseDict(response.json(), AgentCard())


async def _policy(module) -> dict:
    extension = find_extension_by_uri(await _card(module), POLICY_EXTENSION_URI)
    assert extension is not None
    return MessageToDict(extension.params)


@pytest.mark.parametrize("module", AGENTS)
async def test_agent_card_advertises_data_policy(module):
    extension = find_extension_by_uri(await _card(module), POLICY_EXTENSION_URI)

    assert extension is not None
    assert extension.required is False


@pytest.mark.parametrize("module", AGENTS)
async def test_policy_fields_use_known_capability_vocab(module):
    policy = await _policy(module)

    for capability_id, skill_policy in policy["skills"].items():
        assert capabilities.is_known(capability_id)
        requires = set(skill_policy["requires"])
        optional = set(skill_policy["optional"])
        assert capabilities.in_vocab(capability_id, requires | optional) == frozenset()
        assert requires.isdisjoint(optional)


@pytest.mark.parametrize("module", AGENTS)
async def test_policy_share_targets_use_known_capabilities(module):
    policy = await _policy(module)

    for share_policy in policy["shares"].values():
        assert all(
            target == "*" or capabilities.is_known(target)
            for target in share_policy["to"]
        )


async def test_bank_a_policy_includes_handler_requirements_and_limits_account_share():
    policy = await _policy(bank_a)
    requires = set(policy["skills"]["file_relief_claim"]["requires"])

    assert set(bank_a.REQUIRED_CLAIM_FIELDS) <= requires
    assert policy["shares"]["fraud_account.account_number"]["to"] == [
        "suspend_fraud_account"
    ]


async def test_bank_b_policy_includes_handler_requirements():
    policy = await _policy(bank_b)
    requires = set(policy["skills"]["suspend_fraud_account"]["requires"])
    top_level_fields = {path.partition(".")[0] for path in requires}

    assert set(bank_b.REQUIRED_REQUEST_FIELDS) <= top_level_fields | requires


async def test_credit_guard_policy_matches_handler_requirements():
    policy = await _policy(credit_guard)
    requires = set(policy["skills"]["register_identity_theft_block"]["requires"])

    assert {rule["field"] for rule in credit_guard.REQUIRED_FIELDS} == requires


async def test_non_capability_skills_are_not_in_policy():
    assert "check_suspicious_transfer" not in (await _policy(bank_a))["skills"]
    assert "explain_deadlines" not in (await _policy(fss_relief))["skills"]


def test_card_without_extensions_has_no_policy():
    card = build_agent_card(
        name="더미 에이전트",
        description="골격 검증용",
        base_url="http://agent.test",
        mount_path="/agents/dummy",
        skills=DUMMY_SKILLS,
    )

    assert find_extension_by_uri(card, POLICY_EXTENSION_URI) is None
