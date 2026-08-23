"""세션 감사 로그 SSE의 커서, 실시간 전달, heartbeat, 종료를 검증한다."""

import asyncio
import json

import httpx
import pytest

from server.orchestrator import audit
from server.orchestrator.db import connect, now
from server.orchestrator.main import create_orchestrator_app


class _QueueStream(httpx.AsyncByteStream):
    def __init__(self, queue, disconnect, task):
        self.queue = queue
        self.disconnect = disconnect
        self.task = task

    async def __aiter__(self):
        while (chunk := await self.queue.get()) is not None:
            yield chunk

    async def aclose(self):
        self.disconnect.set()
        await asyncio.wait_for(self.task, timeout=1)


class _StreamingASGITransport(httpx.AsyncBaseTransport):
    """HTTPX 기본 ASGI transport의 무한 응답 버퍼링을 피하는 테스트 transport."""

    def __init__(self, app):
        self.app = app
        self.tasks = set()

    async def handle_async_request(self, request):
        queue = asyncio.Queue()
        disconnect = asyncio.Event()
        started = asyncio.Event()
        status = 500
        headers = []
        request_sent = False

        async def receive():
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": await request.aread(), "more_body": False}
            await disconnect.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal status, headers
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = message.get("headers", [])
                started.set()
            elif message["type"] == "http.response.body":
                body = message.get("body", b"")
                if body:
                    await queue.put(body)
                if not message.get("more_body", False):
                    await queue.put(None)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": request.method,
            "scheme": request.url.scheme,
            "path": request.url.path,
            "raw_path": request.url.raw_path.split(b"?")[0],
            "query_string": request.url.query,
            "headers": [(name.lower(), value) for name, value in request.headers.raw],
            "client": ("127.0.0.1", 123),
            "server": (request.url.host, request.url.port),
            "root_path": "",
        }
        task = asyncio.create_task(self.app(scope, receive, send))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        await asyncio.wait_for(started.wait(), timeout=1)
        return httpx.Response(
            status,
            headers=headers,
            stream=_QueueStream(queue, disconnect, task),
            request=request,
        )


def _session(session_id):
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id, created_at, llm_calls) VALUES (?, ?, 0)",
            (session_id, now()),
        )


async def _next_frame(lines):
    frame = []
    async with asyncio.timeout(1):
        async for line in lines:
            if line == "":
                if frame:
                    return frame
            else:
                frame.append(line)
    pytest.fail("SSE frame이 도착하지 않았다")


@pytest.fixture
async def sse_client(monkeypatch):
    monkeypatch.setattr("server.orchestrator.main.SSE_POLL_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr("server.orchestrator.main.SSE_HEARTBEAT_INTERVAL_SECONDS", 0.03)
    transport = _StreamingASGITransport(create_orchestrator_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://baton.test") as client:
        yield client, transport


async def test_cursor_event_fields_and_session_isolation(sse_client):
    client, _transport = sse_client
    _session("mine")
    _session("other")
    skipped = audit.record(session_id="mine", actor="hub", type=audit.ROUTED, detail={"i": 0})
    expected = audit.record(
        session_id="mine", actor="agent:bank-a", type=audit.DELEGATION_SUCCEEDED,
        detail={"receipt_number": "BA-1"}, work_id="w-1"
    )
    audit.record(session_id="other", actor="hub", type=audit.FLOW_FAILED, detail={"secret": True})

    async with client.stream("GET", "/sessions/mine/events", params={"since_id": skipped.id}) as response:
        frame = await _next_frame(response.aiter_lines())

    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    assert frame[0] == f"id: {expected.id}"
    assert frame[1] == f"event: {expected.type}"
    payload = json.loads(frame[2].removeprefix("data: "))
    assert payload == expected.__dict__
    assert "secret" not in json.dumps(payload)


async def test_last_event_id_and_query_cursor_precedence(sse_client):
    client, _transport = sse_client
    _session("s-1")
    first = audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={"i": 1})
    second = audit.record(session_id="s-1", actor="hub", type=audit.ROUTED, detail={"i": 2})

    async with client.stream("GET", "/sessions/s-1/events", headers={"Last-Event-ID": str(first.id)}) as response:
        assert (await _next_frame(response.aiter_lines()))[0] == f"id: {second.id}"
    async with client.stream(
        "GET", "/sessions/s-1/events", params={"since_id": first.id},
        headers={"Last-Event-ID": str(second.id)}
    ) as response:
        assert (await _next_frame(response.aiter_lines()))[0] == f"id: {second.id}"


async def test_event_recorded_after_open_is_delivered(sse_client):
    client, _transport = sse_client
    _session("live")

    async with client.stream("GET", "/sessions/live/events") as response:
        expected = audit.record(session_id="live", actor="hub", type=audit.WORK_UPDATED, detail={})
        frame = await _next_frame(response.aiter_lines())

    assert frame[0] == f"id: {expected.id}"


async def test_idle_stream_sends_heartbeat(sse_client):
    client, _transport = sse_client
    _session("idle")

    async with client.stream("GET", "/sessions/idle/events") as response:
        frame = await _next_frame(response.aiter_lines())

    assert frame == [": heartbeat"]


async def test_client_disconnect_stops_server_task(sse_client):
    client, transport = sse_client
    _session("disconnect")

    async with client.stream("GET", "/sessions/disconnect/events") as response:
        await _next_frame(response.aiter_lines())

    await asyncio.sleep(0)
    assert transport.tasks == set()
