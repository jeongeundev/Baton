"""위임 실행 HTTP API의 즉시 응답·단일 실행권·실패 격리를 검증한다."""

import asyncio

import httpx
import pytest
from fastapi import FastAPI

from server.agents import bank_a
from server.agents.common import llm
from server.mydata import create_mydata_app
from server.orchestrator import audit, dispatch, registry, session, work
from server.orchestrator.main import create_orchestrator_app
from server.run import AGENT_MODULES

BASE_URL = "http://baton.test"


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setenv("BATON_BASE_URL", BASE_URL)

    async def fake_llm(**_kwargs):
        return {
            "accepted": True,
            "receipt_number": "BANKA-FLOW-1",
            "received_at": "2026-08-23T14:20:00+09:00",
            "written_submission": {"basis_date": "2026-08-23"},
            "fraud_account": {
                "matched": True,
                "bank": "은행B",
                "account_number": "302-9911-224466",
                "holder_masked": "박*훈",
                "occurred_at": "2026-08-23T14:02:00+09:00",
                "amount_krw": 4980000,
            },
            "suspicious": True,
            "suspicious_transfer_ids": [],
            "reason": "평소 패턴과 다르다",
            "confidence": "high",
            "damage_summary": "이상 이체",
            "claim_reason_statement": "피해구제를 신청한다",
            "rationale": "의심 계좌다",
            "summary": "신청 초안",
        }

    monkeypatch.setattr(llm, "ask_structured", fake_llm)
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


async def _ready(client):
    session_id = (await client.post("/sessions")).json()["session_id"]
    await client.post(f"/sessions/{session_id}/diagnosis")
    await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency",
        json={"choice": "prosecutor_impersonation"},
    )
    await client.post(f"/sessions/{session_id}/mandate")
    return session_id


async def _wait_finished(session_id):
    for _ in range(200):
        if session.get_execution_state(session_id) != "running":
            return
        await asyncio.sleep(0.01)
    pytest.fail("백그라운드 위임이 끝나지 않았다")


async def test_dispatch_returns_202_before_real_agent_finishes_and_collects_receipt(
    client, monkeypatch
):
    entered = asyncio.Event()
    release = asyncio.Event()
    original = bank_a.EXECUTOR_CLASS.handle

    async def delayed(self, skill_id, payload, prior=None):
        entered.set()
        await release.wait()
        return await original(self, skill_id, payload, prior)

    monkeypatch.setattr(bank_a.EXECUTOR_CLASS, "handle", delayed)
    session_id = await _ready(client)

    response = await client.post(f"/sessions/{session_id}/dispatch")

    assert response.status_code == 202
    assert response.json()["started"] is True
    await asyncio.wait_for(entered.wait(), timeout=1)
    assert session.get_execution_state(session_id) == "running"
    release.set()
    await _wait_finished(session_id)
    assert session.get_execution_state(session_id) == "completed"
    filed = [item for item in work.list_works(session_id) if item.agent_id == "bank-a"]
    assert any(item.status is work.WorkStatus.FILED for item in filed)
    assert any(item.detail.get("receipt_number") for item in filed)
    started = next(
        item
        for item in audit.list_events(session_id=session_id)
        if item.type == audit.DELEGATION_STARTED and item.detail["agent_id"] == "bank-a"
    )
    assert "damage_transfer.occurred_at" in started.detail["fields"]


async def test_second_dispatch_is_409_and_does_not_call_agents_again(client, monkeypatch):
    calls = 0
    original = bank_a.EXECUTOR_CLASS.handle

    async def counted(self, skill_id, payload, prior=None):
        nonlocal calls
        calls += 1
        return await original(self, skill_id, payload, prior)

    monkeypatch.setattr(bank_a.EXECUTOR_CLASS, "handle", counted)
    session_id = await _ready(client)
    assert (await client.post(f"/sessions/{session_id}/dispatch")).status_code == 202
    await _wait_finished(session_id)

    response = await client.post(f"/sessions/{session_id}/dispatch")

    assert response.status_code == 409
    assert calls == 1


async def test_dispatch_without_mandate_calls_no_agent(client, monkeypatch):
    calls = 0

    async def counted(*_args, **_kwargs):
        nonlocal calls
        calls += 1

    monkeypatch.setattr(bank_a.EXECUTOR_CLASS, "handle", counted)
    session_id = (await client.post("/sessions")).json()["session_id"]
    await client.post(f"/sessions/{session_id}/diagnosis")
    await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency", json={"choice": "loan_impersonation"}
    )

    response = await client.post(f"/sessions/{session_id}/dispatch")

    assert 400 <= response.status_code < 500
    assert calls == 0
    assert session.get_execution_state(session_id) == "idle"


async def test_background_failure_closes_state_and_records_reason(client, monkeypatch):
    session_id = await _ready(client)

    async def broken_advance(**_kwargs):
        raise ValueError("profile exploded")

    monkeypatch.setattr(dispatch, "advance", broken_advance)
    assert (await client.post(f"/sessions/{session_id}/dispatch")).status_code == 202
    await _wait_finished(session_id)

    assert session.get_execution_state(session_id) == "failed"
    events = audit.list_events(session_id=session_id)
    assert any(
        item.type == audit.FLOW_FAILED and item.detail["reason"] == "profile exploded"
        for item in events
    )


async def test_a_cancelled_dispatch_is_not_recorded_as_a_flow_failure(client, monkeypatch):
    session_id = await _ready(client)

    async def cancelled_advance(**_kwargs):
        raise asyncio.CancelledError

    monkeypatch.setattr(dispatch, "advance", cancelled_advance)
    assert (await client.post(f"/sessions/{session_id}/dispatch")).status_code == 202
    # 백그라운드 태스크가 취소로 끝날 때까지 이벤트 루프를 넘긴다
    await asyncio.sleep(0.05)

    assert not any(
        item.type == audit.FLOW_FAILED
        for item in audit.list_events(session_id=session_id)
    )
