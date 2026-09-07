"""네트워크 개요 — 세션 없이 "지금 이 네트워크로 무엇이 성립하는가"를 답한다.

심사자가 URL 에 들어와 처음 보는 화면의 데이터원이다. 소비자 세션을 만들기 전에 등록된
기관·능력을 보여주고, 능력이 비어 실행할 수 없는 업무는 그 사실과 빈 자리를 밝힌다.
등록의 효과(기관이 등록되면 업무가 성립한다)가 이 응답에서 즉시 보여야 한다.
"""

import httpx
import pytest
from fastapi import FastAPI

from server.mydata import create_mydata_app
from server.orchestrator import registry
from server.orchestrator.main import create_orchestrator_app
from server.run import AGENT_MODULES

BASE_URL = "http://baton.test"


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setenv("BATON_BASE_URL", BASE_URL)
    root = FastAPI()
    root.mount("/mydata", create_mydata_app())
    for module in AGENT_MODULES:
        root.mount(module.MOUNT_PATH, module.create_app(base_url=BASE_URL))
    orchestrator = create_orchestrator_app()
    root.mount("/", orchestrator)
    transport = httpx.ASGITransport(app=root)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as http_client:
        orchestrator.state.http_client = http_client
        await registry.seed_registry(base_url=BASE_URL, http_client=http_client)
        yield http_client


def _workflow(body: dict, workflow_id: str) -> dict:
    return next(item for item in body["workflows"] if item["id"] == workflow_id)


async def test_network_needs_no_session(client):
    """심사자는 세션을 만들기 전에 네트워크를 볼 수 있어야 한다."""
    response = await client.get("/network")

    assert response.status_code == 200
    body = response.json()
    assert {agent["id"] for agent in body["agents"]} == {
        "bank-a", "bank-b", "fss-relief",
        "card-a", "card-b",
        "card-a-loan", "bank-a-loan", "savings-d-loan",
        "bank-c-deposit", "bank-a-deposit", "savings-d-deposit",
    }


async def test_agent_lists_only_declared_capabilities(client):
    """카드에 광고된 스킬이라도 capability 어휘에 없으면 네트워크 능력이 아니다."""
    body = (await client.get("/network")).json()

    bank_a = next(item for item in body["agents"] if item["id"] == "bank-a")
    ids = {item["id"] for item in bank_a["capabilities"]}
    assert {"file_relief_claim", "transfer_out_autopay"} <= ids
    assert "check_suspicious_transfer" not in ids


async def test_uncovered_capability_blocks_workflow(client):
    """능력을 가진 인증 기관이 없으면 그 업무는 성립하지 않는다고 말한다."""
    body = (await client.get("/network")).json()

    fraud = _workflow(body, "fraud_emergency")
    assert fraud["executable"] is False
    assert "register_identity_theft_block" in {item["capability"] for item in fraud["missing"]}
    step = next(item for item in fraud["steps"] if item["step_id"] == "identity_block")
    assert step["covered"] is False
    assert step["agents"] == []


async def test_covered_workflow_is_executable(client):
    """모든 능력이 채워진 업무는 성립한다고 말한다."""
    body = (await client.get("/network")).json()

    transfer = _workflow(body, "account_transfer")
    assert transfer["executable"] is True
    assert transfer["missing"] == []
    terminate = next(item for item in transfer["steps"] if item["step_id"] == "terminate")
    assert terminate["covered"] is True
    assert {item["id"] for item in terminate["agents"]} == {"bank-a"}


async def test_registering_agent_fills_the_gap(client):
    """기관이 등록되면 비어 있던 자리가 채워진다 — 등록의 효과가 네트워크에 즉시 보인다."""
    session_id = (await client.post("/sessions")).json()["session_id"]

    before = _workflow((await client.get(f"/network?session_id={session_id}")).json(), "fraud_emergency")
    assert before["executable"] is False

    registered = await client.post(
        f"/sessions/{session_id}/registry",
        json={"card_url": f"{BASE_URL}/agents/credit-guard"},
    )
    assert registered.status_code == 201

    body = (await client.get(f"/network?session_id={session_id}")).json()
    after = _workflow(body, "fraud_emergency")
    assert after["executable"] is True
    assert after["missing"] == []
    assert "credit-guard" in {item["id"] for item in body["agents"]}


async def test_session_registration_stays_out_of_global_view(client):
    """세션이 등록한 기관은 세션을 밝히지 않은 조회에 나오지 않는다 (심사자끼리 간섭 금지)."""
    session_id = (await client.post("/sessions")).json()["session_id"]
    await client.post(
        f"/sessions/{session_id}/registry",
        json={"card_url": f"{BASE_URL}/agents/credit-guard"},
    )

    body = (await client.get("/network")).json()

    assert "credit-guard" not in {item["id"] for item in body["agents"]}
    assert _workflow(body, "fraud_emergency")["executable"] is False
