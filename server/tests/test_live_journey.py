"""실제 Anthropic API로 심사자 여정의 LLM 구간을 검증한다."""

import asyncio
import os
import time
from pathlib import Path

import httpx
import pytest
from dotenv import load_dotenv

from server import run
from server.orchestrator import audit

pytestmark = pytest.mark.live

BASE_URL = "http://baton.test"
FRAUD_TYPE = "prosecutor_impersonation"
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
async def client(monkeypatch, tmp_path):
    load_dotenv(ROOT / ".env", override=False)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("ANTHROPIC_API_KEY가 없어 live 테스트를 건너뛴다")

    monkeypatch.setenv(run.BASE_URL_ENV, BASE_URL)
    monkeypatch.setenv("BATON_DB_PATH", str(tmp_path / "live-baton.db"))
    app = run.create_root_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url=BASE_URL, timeout=180
        ) as http_client:
            yield http_client


async def _wait_for_dispatch(client: httpx.AsyncClient, session_id: str) -> list[dict]:
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        response = await client.get(f"/sessions/{session_id}/works")
        assert response.status_code == 200
        works = response.json()["items"]
        delegations = [item for item in works if item["kind"] == "delegation"]
        if len(delegations) == 4 and all(
            item["status"] != "in_progress" for item in delegations
        ):
            return works
        await asyncio.sleep(0.25)
    pytest.fail("실 LLM 위임 실행이 300초 안에 끝나지 않았다")


async def test_live_judge_journey(client):
    timings: dict[str, float] = {}
    total_started = time.monotonic()

    started = await client.post("/sessions")
    assert started.status_code == 201
    session_id = started.json()["session_id"]

    section_started = time.monotonic()
    diagnosed = await client.post(f"/sessions/{session_id}/diagnosis")
    timings["진단"] = time.monotonic() - section_started
    assert diagnosed.status_code == 200
    card = diagnosed.json()["cards"][0]["card"]
    assert card["suspicious"] is True
    assert card["transaction"]["amount_krw"] == 4_980_000
    assert "498만원" in card["summary"]

    registered = await client.post(
        f"/sessions/{session_id}/registry",
        json={"card_url": f"{BASE_URL}/agents/credit-guard"},
    )
    assert registered.status_code == 201
    consent_card = await client.get(f"/sessions/{session_id}/consent-card?workflow_id=fraud_emergency")
    assert consent_card.status_code == 200
    assert {item["agent_id"] for item in consent_card.json()["selected"]} == {
        "bank-a",
        "bank-b",
        "fss-relief",
        "credit-guard",
    }

    consented = await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency", json={"choice": FRAUD_TYPE}
    )
    assert consented.status_code == 201
    mandated = await client.post(f"/sessions/{session_id}/mandate")
    assert mandated.status_code == 201

    section_started = time.monotonic()
    dispatched = await client.post(f"/sessions/{session_id}/dispatch")
    assert dispatched.status_code == 202
    works = await _wait_for_dispatch(client, session_id)
    timings["디스패치 전체"] = time.monotonic() - section_started

    delegations = [item for item in works if item["kind"] == "delegation"]
    assert {item["agent_id"]: item["detail"]["wave"] for item in delegations} == {
        "bank-a": 0,
        "fss-relief": 0,
        "credit-guard": 0,
        "bank-b": 1,
    }
    assert all(item["status"] == "filed" for item in delegations), [
        (item["agent_id"], item["status"], item["detail"]) for item in delegations
    ]
    receipts = {
        item["agent_id"]: item["detail"].get("receipt_number") for item in delegations
    }
    assert all(receipts[agent_id] for agent_id in ("bank-a", "bank-b", "credit-guard"))
    relay = next(
        item
        for item in audit.list_events(session_id=session_id)
        if item.type == audit.RELAY_STARTED
    )
    assert relay.detail["from"] == "bank-a"
    assert relay.detail["to"] == "bank-b"
    assert relay.detail["receipt_number"] == receipts["bank-a"]

    police_work = next(item for item in works if item["kind"] == "police_report")
    reported = await client.post(
        f"/sessions/{session_id}/report-number",
        json={"work_id": police_work["id"], "report_number": "2026-LIVE-001"},
    )
    assert reported.status_code == 200

    requests = await client.get(f"/sessions/{session_id}/requests/bank-a")
    assert requests.status_code == 200
    bank_a_request = requests.json()["items"][0]
    acknowledged = await client.post(
        f"/sessions/{session_id}/requests/bank-a/{bank_a_request['work_id']}/ack"
    )
    assert acknowledged.status_code == 200
    assert acknowledged.json()["status"] == "confirmed"

    section_started = time.monotonic()
    answered = await client.post(
        f"/sessions/{session_id}/brain/question",
        json={"question": "현재 기관별 접수 상태와 남은 법정 시한을 알려줘."},
    )
    timings["brain 질의"] = time.monotonic() - section_started
    assert answered.status_code == 200
    assert answered.json()["answer"].strip()

    section_started = time.monotonic()
    planned = await client.get(f"/sessions/{session_id}/brain/response-plan")
    timings["대응 플랜"] = time.monotonic() - section_started
    assert planned.status_code == 200
    assert planned.json()["plan"].strip()

    timings["총합"] = time.monotonic() - total_started
    print("\n실 LLM 구간별 소요시간")
    print("| 구간 | 초 |")
    print("|---|---:|")
    for name in ("진단", "디스패치 전체", "brain 질의", "대응 플랜", "총합"):
        print(f"| {name} | {timings[name]:.2f} |")
