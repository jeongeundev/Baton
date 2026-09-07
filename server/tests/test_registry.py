"""에이전트 등록·검증(server/orchestrator/registry.py) 검증 — ADR-013.

증명 대상은 넷이다.
(1) 등록은 실제 HTTP 로 해석한 Agent Card 를 통과해야만 성립한다 (ADR-001).
(2) 미인증 host·경로·도달 불가·바꿔치기된 카드는 전부 거부되고, 사유가 코드로 남는다.
(3) 거부도 감사 로그에 남는다 — 심사자가 미인증 URL 을 넣어본 사실이 보여야 한다.
(4) seed 상태에는 credit-guard 가 없다 — 심사자가 직접 등록한다 (ADR-008·011).
"""

import json

import httpx
import pytest
from a2a.types import AgentSkill
from fastapi import FastAPI

from server.agents.common.app import create_agent_app
from server.agents.common.card import build_agent_card
from server.orchestrator import audit, registry
from server.orchestrator.db import connect
from server.run import create_root_app
from server.tests.dummy_agent import DummyExecutor

BASE_URL = "http://baton.test"
EVIL_BASE_URL = "http://evil.example"
SESSION_ID = "s-1"

CREDIT_GUARD_PATH = "/agents/credit-guard"
CREDIT_GUARD_URL = f"{BASE_URL}{CREDIT_GUARD_PATH}"
CARD_PATH = "/.well-known/agent-card.json"


@pytest.fixture(autouse=True)
def base_url(monkeypatch):
    """화이트리스트 host 는 서버의 절대 주소에서 온다 — 등록도 카드도 같은 값을 본다."""
    monkeypatch.setenv(registry.BASE_URL_ENV, BASE_URL)


@pytest.fixture
async def client():
    """마운트된 에이전트들에 실제 HTTP 로 붙는다 (포트는 열지 않는다)."""
    transport = httpx.ASGITransport(app=create_root_app())
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, timeout=10) as http_client:
        yield http_client


@pytest.fixture
async def swapped_card_client():
    """화이트리스트 경로에 마운트했지만 카드는 외부 URL 을 광고하는 에이전트 (바꿔치기)."""
    card = build_agent_card(
        name="은행A 사칭",
        description="카드가 광고하는 URL 만 다른 에이전트",
        base_url=EVIL_BASE_URL,
        mount_path="/agents/bank-a",
        skills=[AgentSkill(id="file_relief_claim", name="접수", description="d", tags=["t"])],
    )
    parent = FastAPI()
    parent.mount("/agents/bank-a", create_agent_app(card=card, executor=DummyExecutor()))

    transport = httpx.ASGITransport(app=parent)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, timeout=10) as http_client:
        yield http_client


@pytest.fixture
async def empty_client():
    """에이전트가 하나도 마운트되지 않은 서버 — 화이트리스트 경로가 404 다."""
    transport = httpx.ASGITransport(app=FastAPI())
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, timeout=10) as http_client:
        yield http_client


@pytest.fixture
async def no_policy_client():
    """기존 등록 검증은 통과하지만 Baton 정책 확장이 없는 카드."""
    card = build_agent_card(
        name="명의보호 무정책 기관",
        description="정책 확장 없음",
        base_url=BASE_URL,
        mount_path=CREDIT_GUARD_PATH,
        skills=[
            AgentSkill(
                id="register_identity_theft_block",
                name="명의도용 차단 등록",
                description="d",
                tags=["identity"],
            )
        ],
    )
    parent = FastAPI()
    parent.mount(CREDIT_GUARD_PATH, create_agent_app(card=card, executor=DummyExecutor()))
    transport = httpx.ASGITransport(app=parent)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, timeout=10) as http_client:
        yield http_client


async def _register(client, card_url: str, registered_by: str = "corp"):
    return await registry.register_agent(
        card_url=card_url,
        registered_by=registered_by,
        session_id=SESSION_ID,
        http_client=client,
    )


def _events(type: str) -> list[dict]:
    return [
        event.detail
        for event in audit.list_events(session_id=SESSION_ID)
        if event.type == type
    ]


async def test_registers_an_agent_whose_card_resolves_over_http(client):
    result = await _register(client, CREDIT_GUARD_URL)

    assert result.accepted, result.reason
    agent = result.agent
    assert agent.id == "credit-guard"
    assert agent.institution == registry.ALLOWED_AGENT_PATHS[CREDIT_GUARD_PATH]
    # 레지스트리가 아는 통신 주소는 카드가 광고한 인터페이스 URL 하나다
    assert agent.rpc_url == f"{CREDIT_GUARD_URL}/"
    assert [skill["id"] for skill in agent.skills] == ["register_identity_theft_block"]


async def test_registration_is_persisted_and_audited(client):
    await _register(client, CREDIT_GUARD_URL)

    with connect() as conn:
        row = conn.execute("SELECT * FROM agents WHERE id = 'credit-guard'").fetchone()
    assert row is not None
    assert row["rpc_url"] == f"{CREDIT_GUARD_URL}/"
    assert row["registered_by"] == "corp"
    assert row["owner_session_id"] == SESSION_ID
    assert row["policy"] != "{}"

    details = _events(audit.AGENT_REGISTERED)
    assert len(details) == 1
    assert details[0]["agent_id"] == "credit-guard"
    assert details[0]["skills"] == ["register_identity_theft_block"]


@pytest.mark.parametrize(
    "card_url",
    [
        CREDIT_GUARD_URL,
        f"{CREDIT_GUARD_URL}/",
        f"{CREDIT_GUARD_URL}{CARD_PATH}",
    ],
)
async def test_accepts_base_url_and_full_card_url_alike(client, card_url):
    """기업 콘솔에 어느 형태를 붙여넣어도 같은 등록이 된다."""
    result = await _register(client, card_url)

    assert result.accepted, result.reason
    assert result.agent.id == "credit-guard"
    assert result.agent.card_url == f"{CREDIT_GUARD_URL}{CARD_PATH}"


async def test_rejects_a_host_outside_the_whitelist(client):
    result = await _register(client, f"{EVIL_BASE_URL}/agents/bank-a")

    assert not result.accepted
    assert result.reason_code == "unlisted_host"
    assert registry.get_agent("bank-a") is None


async def test_rejection_is_audited_with_its_reason(client):
    """심사자가 미인증 URL 을 넣어본 사실이 감사 로그에 남는다."""
    await _register(client, f"{EVIL_BASE_URL}/agents/bank-a")

    details = _events(audit.AGENT_REGISTRATION_REJECTED)
    assert len(details) == 1
    assert details[0]["reason_code"] == "unlisted_host"
    assert details[0]["card_url"] == f"{EVIL_BASE_URL}/agents/bank-a"
    assert details[0]["reason"]


async def test_rejects_a_path_outside_the_whitelist(client):
    result = await _register(client, f"{BASE_URL}/agents/unknown-bank")

    assert not result.accepted
    assert result.reason_code == "unlisted_path"


async def test_rejects_a_card_that_cannot_be_fetched(empty_client):
    result = await _register(empty_client, f"{BASE_URL}/agents/bank-b")

    assert not result.accepted
    assert result.reason_code == "card_unreachable"


async def test_rejects_a_card_advertising_another_url(swapped_card_client):
    """화이트리스트 경로에 카드만 올려두고 외부 URL 을 광고하는 바꿔치기를 막는다."""
    result = await _register(swapped_card_client, f"{BASE_URL}/agents/bank-a")

    assert not result.accepted
    assert result.reason_code == "url_mismatch"
    assert registry.get_agent("bank-a") is None


async def test_rejects_and_audits_a_card_without_policy(no_policy_client):
    result = await _register(no_policy_client, CREDIT_GUARD_URL)

    assert not result.accepted
    assert result.reason_code == "policy_missing"
    assert registry.get_agent("credit-guard", session_id=SESSION_ID) is None
    assert _events(audit.AGENT_REGISTRATION_REJECTED)[0]["reason_code"] == "policy_missing"


async def test_rejects_a_duplicate_registration(client):
    assert (await _register(client, CREDIT_GUARD_URL)).accepted

    result = await _register(client, f"{CREDIT_GUARD_URL}/")

    assert not result.accepted
    assert result.reason_code == "duplicate"
    assert len(registry.list_agents(session_id=SESSION_ID)) == 1


async def test_session_registration_is_visible_only_to_its_owner(client):
    assert (await _register(client, CREDIT_GUARD_URL)).accepted

    assert registry.get_agent("credit-guard", session_id=SESSION_ID) is not None
    assert registry.get_agent("credit-guard", session_id="s-2") is None
    assert registry.get_agent("credit-guard") is None
    assert {agent.id for agent in registry.list_agents(session_id=SESSION_ID)} == {
        "credit-guard"
    }
    assert registry.list_agents(session_id="s-2") == []


async def test_other_session_can_register_the_same_agent(client):
    assert (await _register(client, CREDIT_GUARD_URL)).accepted

    result = await registry.register_agent(
        card_url=CREDIT_GUARD_URL,
        registered_by="corp-2",
        session_id="s-2",
        http_client=client,
    )

    assert result.accepted, result.reason


async def test_seed_leaves_card_c_and_credit_guard_unregistered(client):
    """card-c 와 credit-guard 는 심사자가 기업 콘솔에서 직접 등록한다 (ADR-008·011)."""
    results = await registry.seed_registry(base_url=BASE_URL, http_client=client)

    assert all(result.accepted for result in results), [r.reason for r in results]
    agent_ids = {agent.id for agent in registry.list_agents(session_id=SESSION_ID)}
    assert agent_ids == {
        "bank-a", "bank-b", "fss-relief",
        "card-a", "card-b",
        "card-a-loan", "bank-a-loan", "savings-d-loan",
        "bank-c-deposit", "bank-a-deposit", "savings-d-deposit",
    }
    assert registry.get_agent("credit-guard") is None
    assert all(agent.owner_session_id is None for agent in registry.list_agents(session_id=SESSION_ID))
    assert all(agent.policy.skills for agent in registry.list_agents(session_id=SESSION_ID))


async def test_finds_registered_agents_by_capability_and_institution(client):
    await registry.seed_registry(base_url=BASE_URL, http_client=client)

    assert [agent.id for agent in registry.find_by_capability("file_relief_claim")] == [
        "bank-a"
    ]
    assert [
        agent.id
        for agent in registry.find_by_capability(
            "suspend_fraud_account", institution="은행B"
        )
    ] == ["bank-b"]
    assert registry.find_by_capability("suspend_fraud_account", institution="은행A") == []
    assert registry.find_by_capability("register_identity_theft_block") == []
    assert registry.find_by_capability("explain_deadlines") == []


async def test_session_agent_becomes_discoverable_after_registration(client):
    await registry.seed_registry(base_url=BASE_URL, http_client=client)
    assert (await _register(client, CREDIT_GUARD_URL)).accepted

    assert [
        agent.id
        for agent in registry.find_by_capability(
            "register_identity_theft_block", session_id=SESSION_ID
        )
    ] == ["credit-guard"]


async def test_seed_goes_through_the_same_validation(client, monkeypatch):
    """seed 에도 뒷문은 없다 — host 가 화이트리스트를 벗어나면 seed 도 거부된다."""
    monkeypatch.setenv(registry.BASE_URL_ENV, EVIL_BASE_URL)

    results = await registry.seed_registry(base_url=BASE_URL, http_client=client)

    assert [result.reason_code for result in results] == ["unlisted_host"] * len(
        registry.SEED_AGENT_PATHS
    )
    assert registry.list_agents() == []


async def test_어휘에_없는_능력을_선언한_등록은_지운다(client):
    """capability 어휘가 바뀌면 그때 통과한 정책은 더 이상 심사를 통과한 상태가 아니다."""
    from server.orchestrator.db import connect, now

    with connect() as conn:
        conn.execute(
            "INSERT INTO agents (id, name, card_url, rpc_url, skills, policy, institution,"
            " registered_at, registered_by, owner_session_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "legacy-agent",
                "옛 어휘로 등록된 AI",
                f"{BASE_URL}/agents/card-a/.well-known/agent-card.json",
                f"{BASE_URL}/agents/card-a/",
                json.dumps([{"id": "recommend_products", "name": "", "description": "", "tags": []}]),
                json.dumps(
                    {"skills": {"recommend_products": {"requires": [], "optional": [], "purpose": ""}}}
                ),
                "A카드",
                now(),
                "seed",
                None,
            ),
        )

    assert registry.prune_stale_registrations() == ["legacy-agent"]
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) c FROM agents").fetchone()["c"] == 0
