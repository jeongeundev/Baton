"""Capability 기반 기관 발견과 응답 바인딩의 안전 경계를 검증한다."""

import inspect

import httpx
import pytest
from a2a.types import AgentSkill
from fastapi import FastAPI

from server.agents.common.app import create_agent_app
from server.agents.common.card import build_agent_card
from server.orchestrator import audit, discovery, profile, registry
from server.orchestrator.a2a_client import AgentReply
from server.orchestrator.workflows.fraud_emergency import WORKFLOW
from server.run import create_root_app
from server.tests.dummy_agent import DummyExecutor

BASE_URL = "http://baton.test"
SESSION_ID = "s-1"
CREDIT_GUARD_URL = f"{BASE_URL}/agents/credit-guard"


@pytest.fixture(autouse=True)
def base_url_and_profile(monkeypatch):
    monkeypatch.setenv(registry.BASE_URL_ENV, BASE_URL)
    monkeypatch.setattr(
        profile,
        "load_profile",
        lambda session_id: (
            {"institution_name": "은행A"} if session_id == SESSION_ID else None
        ),
    )


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=create_root_app())
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, timeout=10) as value:
        yield value


@pytest.fixture
async def seeded(client):
    await registry.seed_registry(base_url=BASE_URL, http_client=client)
    return client


def _reply(*, status="ok", bank="은행B", matched=True):
    fraud_account = {"matched": matched}
    if bank is not None:
        fraud_account.update(bank=bank, account_number="222-333")
    return AgentReply(
        agent_id="bank-a",
        skill_id="file_relief_claim",
        status=status,
        data={
            "accepted": status == "ok",
            "receipt_number": "A-001",
            "fraud_account": fraud_account,
        },
        elapsed_ms=1,
    )


def _by_step(items):
    return {item.step.id: item for item in items}


def _skipped_by_step(result):
    return {item.step_id: item for item in result.skipped}


async def test_seed_resolves_capabilities_and_keeps_reply_binding_pending(seeded):
    result = discovery.resolve(WORKFLOW, session_id=SESSION_ID)

    resolved = _by_step(result.resolved)
    assert resolved["relief_claim"].agent.id == "bank-a"
    assert resolved["relief_claim"].bound_by == "profile_institution"
    assert resolved["relief_draft"].agent.id == "fss-relief"
    assert resolved["relief_draft"].bound_by == "any"
    assert _skipped_by_step(result)["identity_block"].code == "not_found"
    pending = _by_step(result.pending)["suspend"]
    assert pending.role == "은행A가 확인한 수취은행"
    assert pending.depends_on == "relief_claim"
    assert result.agent_for("suspend") is None
    assert result.is_pending("suspend")


async def test_registered_credit_guard_becomes_discoverable(seeded):
    registration = await registry.register_agent(
        card_url=CREDIT_GUARD_URL,
        registered_by="corp",
        session_id=SESSION_ID,
        http_client=seeded,
    )
    assert registration.accepted, registration.reason

    result = discovery.resolve(WORKFLOW, session_id=SESSION_ID)

    assert result.agent_for("identity_block").id == "credit-guard"


async def test_reply_discovers_registered_institution_and_audits_it(seeded):
    result = discovery.resolve(
        WORKFLOW, session_id=SESSION_ID, replies={"relief_claim": _reply()}
    )

    suspend = result.resolved_for("suspend")
    assert suspend.agent.id == "bank-b"
    assert suspend.bound_by == "from_reply:relief_claim.fraud_account.bank"
    events = audit.list_events_of_type(
        session_id=SESSION_ID, type=audit.AGENT_DISCOVERED
    )
    assert events[-1].detail == {
        "step_id": "suspend",
        "capability": "suspend_fraud_account",
        "agent_id": "bank-b",
        "name": suspend.agent.name,
        "bound_by": suspend.bound_by,
        "institution": "은행B",
    }


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        (_reply(bank=None, matched=False), "not_bindable"),
        (_reply(status="failed"), "not_bindable"),
        (_reply(bank="은행Z"), "not_found"),
    ],
)
async def test_unusable_or_untrusted_reply_never_becomes_a_target(seeded, reply, code):
    result = discovery.resolve(
        WORKFLOW, session_id=SESSION_ID, replies={"relief_claim": reply}
    )

    assert result.agent_for("suspend") is None
    assert _skipped_by_step(result)["suspend"].code == code


async def test_ambiguous_candidates_are_not_chosen(seeded, monkeypatch):
    original = registry.find_by_capability

    def ambiguous(capability_id, **kwargs):
        found = original(capability_id, **kwargs)
        if capability_id == "draft_relief_application":
            first = found[0]
            second = registry.RegisteredAgent(
                id="another-fss",
                name=first.name,
                card_url=first.card_url,
                rpc_url=first.rpc_url,
                skills=first.skills,
                institution=first.institution,
                registered_at=first.registered_at,
                registered_by=first.registered_by,
                policy=first.policy,
                owner_session_id=first.owner_session_id,
            )
            return [first, second]
        return found

    monkeypatch.setattr(registry, "find_by_capability", ambiguous)

    result = discovery.resolve(WORKFLOW, session_id=SESSION_ID)

    assert result.agent_for("relief_draft") is None
    assert _skipped_by_step(result)["relief_draft"].code == "ambiguous"


async def test_policyless_card_is_rejected_before_discovery():
    card = build_agent_card(
        name="명의보호 무정책 기관",
        description="정책 확장 없음",
        base_url=BASE_URL,
        mount_path="/agents/credit-guard",
        skills=[
            AgentSkill(
                id="register_identity_theft_block",
                name="차단",
                description="d",
                tags=["identity"],
            )
        ],
    )
    app = FastAPI()
    app.mount(
        "/agents/credit-guard", create_agent_app(card=card, executor=DummyExecutor())
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
        registration = await registry.register_agent(
            card_url=CREDIT_GUARD_URL,
            registered_by="corp",
            session_id=SESSION_ID,
            http_client=client,
        )

    assert not registration.accepted
    assert registration.reason_code == "policy_missing"
    assert (
        discovery.resolve(WORKFLOW, session_id=SESSION_ID).agent_for("identity_block")
        is None
    )


async def test_audit_records_resolved_pending_skipped_and_reasons(seeded):
    discovery.resolve(WORKFLOW, session_id=SESSION_ID)

    routed = audit.list_events_of_type(session_id=SESSION_ID, type=audit.ROUTED)[-1].detail
    assert routed["workflow_id"] == WORKFLOW.id
    assert {item["step_id"] for item in routed["resolved"]} == {
        "relief_claim",
        "relief_draft",
    }
    assert routed["pending"][0]["step_id"] == "suspend"
    assert routed["skipped"][0]["step_id"] == "identity_block"
    assert all(item["reason"] for item in routed["resolved"] + routed["skipped"])
    pending = audit.list_events_of_type(
        session_id=SESSION_ID, type=audit.DISCOVERY_PENDING
    )
    assert pending[-1].detail["step_id"] == "suspend"


def test_discovery_has_no_broadcast_lookup():
    assert "list_agents" not in inspect.getsource(discovery)
