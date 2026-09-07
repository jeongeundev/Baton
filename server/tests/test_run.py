"""단일 프로세스 일괄 기동(server/run.py) 검증 — ADR-007.

증명 대상은 넷이다.
(1) 에이전트 4종과 모의 마이데이터 서버가 ARCHITECTURE 구성도 그대로의 경로에 마운트된다.
(2) 각 카드의 url 이 마운트 경로를 포함한 절대 URL 이다 — 오케스트레이터는 이 URL 로만 찾아간다.
(3) A2A 통신이 실제 HTTP 포트 위에서 이뤄진다 (ADR-001). 같은 프로세스에 있다는 것은
    배포 편의일 뿐이므로, 함수 직접 호출로는 이 주장이 증명되지 않는다.
(4) ANTHROPIC_API_KEY 없이도 기동된다 — 키가 필요한 것은 LLM 스킬 실행 시점뿐이다.
"""

import asyncio
import socket
import threading

import httpx
import pytest
import uvicorn
from a2a.client import A2ACardResolver, ClientConfig, ClientFactory
from a2a.helpers import get_data_parts, new_data_part
from a2a.types import Message, Role, SendMessageRequest

from server import run
from server.mydata import server as mydata

BASE_URL = "http://baton.test"

# ARCHITECTURE 구성도의 마운트 경로 — 하이픈이다 (파이썬 패키지만 언더스코어)
AGENT_MOUNTS = {
    "/agents/bank-a": {"check_suspicious_transfer", "file_relief_claim", "transfer_out_autopay"},
    "/agents/bank-b": {"suspend_fraud_account", "transfer_in_autopay"},
    "/agents/fss-relief": {"draft_relief_application", "explain_deadlines"},
    "/agents/credit-guard": {"register_identity_theft_block"},
    "/agents/card-a": {"recommend_card_products"},
    "/agents/card-b": {"recommend_card_products"},
    "/agents/card-c": {"recommend_card_products"},
    "/agents/card-a-loan": {"recommend_loan_products"},
    "/agents/bank-a-loan": {"recommend_loan_products"},
    "/agents/savings-d-loan": {"recommend_loan_products"},
    "/agents/bank-c-deposit": {"recommend_deposit_products"},
    "/agents/bank-a-deposit": {"recommend_deposit_products"},
    "/agents/savings-d-deposit": {"recommend_deposit_products"},
}

# 규칙 기반이라 LLM 키 없이 끝까지 실행되는 유일한 에이전트 — 실제 포트 왕복에 쓴다 (ADR-008)
CREDIT_GUARD_MOUNT = "/agents/credit-guard"
CREDIT_GUARD_REQUEST = {
    "skill_id": "register_identity_theft_block",
    "payload": {
        "name": "김도현",
        "resident_registration_number": "910417-1234567",
        "mobile_phone": "010-2345-6789",
        "phone": "02-3456-7890",
        "address": "서울특별시 중구 세종대로 110",
    },
}


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv(run.BASE_URL_ENV, BASE_URL)
    return run.create_root_app()


def test_runtime_port_uses_injected_value_and_keeps_local_default(monkeypatch):
    monkeypatch.delenv(run.PORT_ENV, raising=False)
    assert run.runtime_port() == 8000

    monkeypatch.setenv(run.PORT_ENV, "8080")
    assert run.runtime_port() == 8080


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url=BASE_URL, timeout=5
    ) as http_client:
        yield http_client


@pytest.fixture
async def live_base_url(monkeypatch):
    """빈 포트를 잡아 실제 uvicorn 서버를 띄운다. 고정 포트는 이미 뜬 서버와 충돌한다."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    base_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
    monkeypatch.setenv(run.BASE_URL_ENV, base_url)

    server = uvicorn.Server(uvicorn.Config(run.create_root_app(), log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("서버가 기동되지 않았다")
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()


@pytest.mark.parametrize(("mount_path", "skill_ids"), AGENT_MOUNTS.items())
async def test_every_agent_card_is_served_at_its_mount_path(client, mount_path, skill_ids):
    response = await client.get(f"{mount_path}/.well-known/agent-card.json")

    assert response.status_code == 200
    card = response.json()
    assert {skill["id"] for skill in card["skills"]} == skill_ids
    # 카드의 url 은 마운트 경로를 포함한 절대 URL 이다
    assert card["supportedInterfaces"][0]["url"] == f"{BASE_URL}{mount_path}/"


async def test_mydata_server_is_mounted(client):
    response = await client.post(
        f"/mydata{mydata.TOKEN_PATH}",
        data={
            "org_code": mydata.ORG_CODE,
            "grant_type": "authorization_code",
            "code": mydata.DEMO_AUTHORIZATION_CODE,
            "client_id": mydata.DEMO_CLIENT_ID,
            "client_secret": mydata.DEMO_CLIENT_SECRET,
            "redirect_uri": mydata.DEMO_REDIRECT_URI,
        },
    )

    assert response.status_code == 200
    assert response.json()["access_token"]


async def test_health_reports_the_mounted_subapps(client):
    response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert set(body["mounts"]) == {"/mydata", *AGENT_MOUNTS, "/"}


async def test_root_lifespan_prepares_orchestrator_and_seeds_the_registry(app):
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as http_client:
            session_id = (await http_client.post("/sessions")).json()["session_id"]
            response = await http_client.get(f"/sessions/{session_id}/registry")

    assert response.status_code == 200
    assert {item["id"] for item in response.json()["items"]} == {
        "bank-a", "bank-b", "fss-relief",
        "card-a", "card-b",
        "card-a-loan", "bank-a-loan", "savings-d-loan",
        "bank-c-deposit", "bank-a-deposit", "savings-d-deposit",
    }


async def test_boots_without_anthropic_api_key(monkeypatch):
    """키 없이도 기동에 성공한다 — 키가 필요한 것은 LLM 스킬 실행 시점뿐이다."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv(run.BASE_URL_ENV, BASE_URL)

    app = run.create_root_app()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as http_client:
        assert (await http_client.get("/health")).status_code == 200
        card = await http_client.get("/agents/bank-a/.well-known/agent-card.json")
    assert card.status_code == 200


async def test_a2a_client_talks_to_a_mounted_agent_over_real_http(live_base_url):
    """실제 포트 위에서 A2A 클라이언트가 카드를 해석하고 message/send 를 왕복한다 (ADR-001)."""
    agent_url = f"{live_base_url}{CREDIT_GUARD_MOUNT}"
    async with httpx.AsyncClient(timeout=10) as http_client:
        # 카드를 실제 HTTP 로 해석하고, 카드가 광고한 URL 로만 통신한다
        card = await A2ACardResolver(http_client, agent_url).get_agent_card()
        assert card.supported_interfaces[0].url == f"{agent_url}/"

        factory = ClientFactory(ClientConfig(httpx_client=http_client, streaming=False))
        client = factory.create(card)

        message = Message(
            role=Role.ROLE_USER, message_id="m-1", parts=[new_data_part(CREDIT_GUARD_REQUEST)]
        )
        envelope = None
        async for event in client.send_message(SendMessageRequest(message=message)):
            if event.WhichOneof("payload") == "task":
                envelope = get_data_parts(event.task.artifacts[0].parts)[0]
                break

    assert envelope is not None, "응답이 없다"
    assert envelope["status"] == "ok"
    assert envelope["skill_id"] == CREDIT_GUARD_REQUEST["skill_id"]
    assert envelope["data"]["registration_number"].startswith("CGUARD-")


def test_reset_agent_demo_state_restores_terminated_autopays():
    """세션이 새로 시작되면 앞 심사자가 옮겨 놓은 자동이체가 되돌아온다."""
    import asyncio

    from server.agents import bank_a
    from server.run import reset_agent_demo_state

    executor = bank_a.EXECUTOR_CLASS()
    payload = {
        "applicant_name": "김도현",
        "applicant_birth_date": "1991-04-17",
        "applicant_contact": "010-2345-6789",
        "source_account": {"bank": "은행A", "account_number": "110-2345-678901"},
    }
    first = asyncio.run(executor.handle("transfer_out_autopay", payload))
    assert first["accepted"] is True
    assert asyncio.run(executor.handle("transfer_out_autopay", payload))["accepted"] is False

    reset_agent_demo_state()

    assert asyncio.run(executor.handle("transfer_out_autopay", payload))["accepted"] is True
