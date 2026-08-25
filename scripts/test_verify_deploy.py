"""배포 외부 점검기의 네트워크 없는 동작 테스트."""

import asyncio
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


class EmptyStream(httpx.AsyncByteStream):
    """헤더는 200 인데 이벤트 바이트가 하나도 오지 않는 스트림."""

    async def __aiter__(self):
        for chunk in ():
            yield chunk


class HangingStream(httpx.AsyncByteStream):
    """첫 바이트가 타임아웃 안에 도착하지 않는 스트림 — 프록시 버퍼링 증상."""

    async def __aiter__(self):
        await asyncio.sleep(10)
        yield b"id: 1\ndata: {}\n\n"


SSE_STREAMS = {"ok": EventStream, "empty": EmptyStream, "hanging": HangingStream}


def mock_transport(
    *,
    mismatched_card: str | None = None,
    preflight_cors: bool = True,
    sse_stream: str = "ok",
    session_status: int = 201,
):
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
            if session_status != 201:
                return httpx.Response(session_status, json={}, headers=cors_headers)
            return httpx.Response(201, json={"session_id": "session-1"}, headers=cors_headers)
        if path == "/sessions/session-1/events":
            return httpx.Response(
                200,
                stream=SSE_STREAMS[sse_stream](),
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


@pytest.mark.asyncio
async def test_empty_sse_stream_fails_only_sse():
    async with httpx.AsyncClient(
        transport=mock_transport(sse_stream="empty"), base_url=API_BASE
    ) as client:
        results = await verify_deploy.verify(client, API_BASE, WEB_ORIGIN, sse_timeout=0.1)

    failed = [result for result in results if not result.passed]
    assert [result.name for result in failed] == ["sse"]
    assert "버퍼링" in failed[0].detail
    assert "empty stream" in failed[0].detail


@pytest.mark.asyncio
async def test_sse_first_byte_timeout_fails_only_sse():
    async with httpx.AsyncClient(
        transport=mock_transport(sse_stream="hanging"), base_url=API_BASE
    ) as client:
        results = await verify_deploy.verify(client, API_BASE, WEB_ORIGIN, sse_timeout=0.1)

    failed = [result for result in results if not result.passed]
    assert [result.name for result in failed] == ["sse"]
    assert "timeout=0.1s" in failed[0].detail


@pytest.mark.asyncio
async def test_session_error_reports_status_not_cors():
    async with httpx.AsyncClient(
        transport=mock_transport(session_status=500), base_url=API_BASE
    ) as client:
        results = await verify_deploy.verify(client, API_BASE, WEB_ORIGIN, sse_timeout=0.1)

    failed = {result.name: result.detail for result in results if not result.passed}
    assert sorted(failed) == ["cors-request", "sse"]
    assert "status=500" in failed["cors-request"]
    assert "BATON_WEB_ORIGINS" not in failed["cors-request"]
