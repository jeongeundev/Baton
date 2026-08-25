"""배포 외부 점검기의 네트워크 없는 동작 테스트."""

import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))
import verify_deploy


API_BASE = "https://api.baton.test"
WEB_ORIGIN = "https://baton.test"
AGENT_IDS = ("bank-a", "bank-b", "fss-relief", "credit-guard")


class EventStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b"id: 1\nevent: session_started\ndata: {}\n\n"


def mock_transport(*, mismatched_card: str | None = None, preflight_cors: bool = True):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        cors_headers = {"access-control-allow-origin": WEB_ORIGIN}
        if path == "/health":
            return httpx.Response(
                200,
                json={
                    "status": "ok",
                    "mounts": ["/mydata", *(f"/agents/{item}" for item in AGENT_IDS), "/"],
                },
            )
        if path == "/meta":
            return httpx.Response(200, json={"demo_notice": "demo"})
        if path.endswith("/.well-known/agent-card.json"):
            agent_id = path.split("/")[2]
            host = "wrong.baton.test" if agent_id == mismatched_card else "api.baton.test"
            return httpx.Response(
                200,
                json={"supportedInterfaces": [{"url": f"https://{host}/agents/{agent_id}/"}]},
            )
        if path == "/sessions" and request.method == "OPTIONS":
            headers = cors_headers if preflight_cors else {}
            return httpx.Response(200, headers=headers)
        if path == "/sessions" and request.method == "POST":
            return httpx.Response(201, json={"session_id": "session-1"}, headers=cors_headers)
        if path == "/sessions/session-1/events":
            return httpx.Response(
                200,
                stream=EventStream(),
                headers={"content-type": "text/event-stream", **cors_headers},
            )
        raise AssertionError(f"unexpected request: {request.method} {path}")

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_all_healthy_responses_pass():
    async with httpx.AsyncClient(transport=mock_transport(), base_url=API_BASE) as client:
        results = await verify_deploy.verify(client, API_BASE, WEB_ORIGIN, sse_timeout=0.1)

    assert [result.name for result in results] == [
        "health",
        "meta",
        "agent-cards",
        "cors-preflight",
        "cors-request",
        "sse",
    ]
    assert all(result.passed for result in results)


@pytest.mark.asyncio
async def test_card_host_mismatch_fails_only_agent_cards():
    async with httpx.AsyncClient(
        transport=mock_transport(mismatched_card="bank-b"), base_url=API_BASE
    ) as client:
        results = await verify_deploy.verify(client, API_BASE, WEB_ORIGIN, sse_timeout=0.1)

    failed = [result for result in results if not result.passed]
    assert [result.name for result in failed] == ["agent-cards"]
    assert "BATON_BASE_URL" in failed[0].detail
    assert "bank-b" in failed[0].detail


@pytest.mark.asyncio
async def test_missing_preflight_cors_header_fails_only_preflight():
    async with httpx.AsyncClient(
        transport=mock_transport(preflight_cors=False), base_url=API_BASE
    ) as client:
        results = await verify_deploy.verify(client, API_BASE, WEB_ORIGIN, sse_timeout=0.1)

    failed = [result for result in results if not result.passed]
    assert [result.name for result in failed] == ["cors-preflight"]
    assert "BATON_WEB_ORIGINS" in failed[0].detail
    assert WEB_ORIGIN in failed[0].detail
