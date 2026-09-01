"""세션 영속화·격리·호출 제한 검증."""

import json

import httpx
import pytest

from server.orchestrator import audit, diagnosis, session, work
from server.orchestrator.db import connect
from server.orchestrator.profile import MydataError, load_profile
from server.run import create_root_app

BASE_URL = "http://baton.test"
DEMO_AUTHORIZATION_CODE = "baton-demo-consent-code"
NAME = "김도현"
RESIDENT_REGISTRATION_NUMBER = "910417-1234567"


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=create_root_app())
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, timeout=10) as value:
        yield value


async def test_start_session_persists_profile_session_and_safe_audit(client):
    started = await session.start_session(base_url=BASE_URL, http_client=client)

    assert load_profile(started.id) is not None
    assert session.get_session(started.id) == started
    events = audit.list_events(session_id=started.id)
    assert [event.type for event in events][-1] == audit.SESSION_STARTED
    assert events[-1].detail["received_fields"]
    rendered = json.dumps(events[-1].detail, ensure_ascii=False)
    assert NAME not in rendered
    assert RESIDENT_REGISTRATION_NUMBER not in rendered


async def test_mydata_failure_does_not_create_a_session(client):
    with pytest.raises(MydataError):
        await session.start_session(
            base_url=BASE_URL,
            http_client=client,
            authorization_code="not-the-consented-code",
        )

    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS count FROM sessions").fetchone()["count"] == 0


async def test_sessions_isolate_work_and_audit(client):
    first = await session.start_session(base_url=BASE_URL, http_client=client)
    second = await session.start_session(base_url=BASE_URL, http_client=client)

    diagnosis.diagnose(first.id)

    assert work.list_works(second.id) == []
    assert all(event.session_id == first.id for event in audit.list_events(session_id=first.id))
    assert all(event.session_id == second.id for event in audit.list_events(session_id=second.id))
    assert audit.DIAGNOSED not in {
        event.type for event in audit.list_events(session_id=second.id)
    }


def test_consume_llm_call_refuses_calls_beyond_the_limit():
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id, created_at, llm_calls) VALUES (?, ?, ?)",
            ("s-limit", "2026-08-23T00:00:00+09:00", session.LLM_CALL_LIMIT - 1),
        )

    assert session.consume_llm_call("s-limit") == 0
    with pytest.raises(session.SessionError, match="llm_limit_exceeded"):
        session.consume_llm_call("s-limit")


def test_execution_can_pause_and_resume_from_waiting_input():
    with connect() as conn:
        conn.execute("INSERT INTO sessions (id, created_at) VALUES (?, ?)", ("s-resume", "2026-09-02T00:00:00+09:00"))
    assert session.acquire_execution("s-resume") is True
    session.pause_execution("s-resume")
    assert session.get_execution_state("s-resume") == "waiting_input"
    assert session.acquire_execution("s-resume") is True
    with pytest.raises(ValueError):
        session.pause_execution("missing")


async def test_wrong_authorization_code_cannot_start_a_session(client):
    with pytest.raises(MydataError):
        await session.start_session(
            base_url=BASE_URL,
            http_client=client,
            authorization_code="wrong-code",
        )
