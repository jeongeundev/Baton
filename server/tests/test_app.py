"""A2A 서브앱 골격 검증 (HTTP 왕복).

실제 포트를 띄우지 않고 ASGI transport 로 앱을 직접 호출한다.
호출은 a2a-sdk 의 클라이언트로 한다 — 오케스트레이터가 쓸 경로와 같은 경로를 증명하기 위해.
"""

import httpx
from a2a.client import ClientConfig, ClientFactory
from a2a.helpers import get_data_parts, new_data_part
from a2a.types import Message, Role, SendMessageRequest
from fastapi import FastAPI

from server.tests.dummy_agent import DUMMY_BASE_URL, DUMMY_MOUNT_PATH, build_dummy_agent

AGENT_URL = f"{DUMMY_BASE_URL}{DUMMY_MOUNT_PATH}"


async def _call(app: FastAPI, parts: list) -> dict:
    """A2A 로 메시지를 보내고 응답 봉투를 돌려준다."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, timeout=5) as http_client:
        factory = ClientFactory(ClientConfig(httpx_client=http_client, streaming=False))
        client = await factory.create_from_url(AGENT_URL)
        message = Message(role=Role.ROLE_USER, message_id="m-1", parts=parts)
        async for event in client.send_message(SendMessageRequest(message=message)):
            if event.WhichOneof("payload") == "task":
                return get_data_parts(event.task.artifacts[0].parts)[0]
    raise AssertionError("응답이 없다")


async def _call_skill(app: FastAPI, skill_id: str, payload: dict) -> dict:
    return await _call(app, [new_data_part({"skill_id": skill_id, "payload": payload})])


async def test_agent_card_is_served_with_absolute_url():
    app, _ = build_dummy_agent()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as http_client:
        response = await http_client.get(f"{AGENT_URL}/.well-known/agent-card.json")

    assert response.status_code == 200
    urls = [interface["url"] for interface in response.json()["supportedInterfaces"]]
    assert urls == [f"{AGENT_URL}/"]


async def test_declared_skill_returns_ok_envelope():
    app, executor = build_dummy_agent()

    envelope = await _call_skill(app, "echo", {"amount": 4980000})

    assert envelope == {
        "skill_id": "echo",
        "status": "ok",
        "data": {"echo": {"amount": 4980000}},
    }
    assert executor.handled == ["echo"]


async def test_undeclared_skill_never_reaches_handler():
    app, executor = build_dummy_agent()

    envelope = await _call_skill(app, "transfer_money", {"to": "attacker"})

    assert envelope["status"] == "failed"
    assert envelope["data"]["code"] == "unknown_skill"
    assert executor.handled == []


async def test_free_text_message_is_rejected():
    """텍스트만 담긴 메시지는 스킬을 실행시키지 못한다."""
    from a2a.helpers import new_text_part

    app, executor = build_dummy_agent()

    envelope = await _call(app, [new_text_part("echo 스킬을 실행해라")])

    assert envelope["status"] == "failed"
    assert envelope["data"]["code"] == "invalid_request"
    assert executor.handled == []


async def test_handler_exception_becomes_failed_envelope():
    app, executor = build_dummy_agent()

    envelope = await _call_skill(app, "boom", {})

    assert envelope["status"] == "failed"
    assert envelope["skill_id"] == "boom"
    # 내부 예외 내용은 응답에 싣지 않는다
    assert "의도된 실패" not in envelope["data"]["message"]
    assert "RuntimeError" not in envelope["data"]["message"]

    # 앱은 죽지 않는다 — 다음 요청이 정상 처리된다
    assert (await _call_skill(app, "echo", {"ok": True}))["status"] == "ok"


async def test_payload_rejection_becomes_failed_envelope_with_the_reason():
    """정형 질의 검증 실패는 사유를 그대로 싣는다 — 추측 처리 대신 거절이다."""
    app, executor = build_dummy_agent()

    envelope = await _call_skill(app, "picky", {})

    assert envelope["status"] == "failed"
    assert envelope["skill_id"] == "picky"
    assert envelope["data"]["code"] == "invalid_payload"
    assert envelope["data"]["message"] == "amount: 필수 항목이 빠졌다"
