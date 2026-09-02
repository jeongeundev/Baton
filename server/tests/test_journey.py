"""PRD 심사자 여정 1~7을 배포 앱의 HTTP 인터페이스로 검증한다."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from server import run
from server.agents.common import llm
from server.orchestrator import audit, brain, consent, registry, session
from server.orchestrator.db import connect

BASE_URL = "http://baton.test"
FRAUD_TYPE = "prosecutor_impersonation"


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv(run.BASE_URL_ENV, BASE_URL)

    wave_one_calls: set[str] = set()
    wave_one_ready = asyncio.Event()
    bank_b_followed_wave_one = False

    async def fake_agent_llm(*, system, **_kwargs):
        nonlocal bank_b_followed_wave_one
        if "은행의 피해구제 신청 접수" in system:
            wave_one_calls.add("bank-a")
        elif "금융감독원의 피해구제 상담" in system:
            wave_one_calls.add("fss-relief")
        elif "입금은행" in system:
            bank_b_followed_wave_one = wave_one_ready.is_set()
        if len(wave_one_calls) == 2:
            wave_one_ready.set()
        if wave_one_calls and not wave_one_ready.is_set():
            await asyncio.wait_for(wave_one_ready.wait(), timeout=1)
        return {
            "suspicious": True,
            "suspicious_transfer_ids": ["tx-004"],
            "reason": "평소 패턴과 다르다",
            "confidence": "high",
            "damage_summary": "오늘 14:02 498만원 이체 피해",
            "claim_reason_statement": "검찰 사칭 전화를 받고 이체했다.",
            "rationale": "다수 피해 신고와 일치한다.",
            "summary": "서면 신청서류를 3영업일 안에 제출해야 한다.",
        }

    # brain 도 실제 코드가 돈다 — mock 하는 것은 SDK 호출뿐이다
    brain_tools: set[str] = set()

    class FakeRunner:
        async def until_done(self):
            return SimpleNamespace(
                content=[
                    SimpleNamespace(
                        type="text",
                        text=(
                            "완료 항목: 기관 접수 완료\n"
                            "남은 항목: 피해구제 서면 서류를 3영업일 내 제출"
                        ),
                    )
                ]
            )

    class FakeMessages:
        def tool_runner(self, **kwargs):
            brain_tools.update(tool.name for tool in kwargs["tools"])
            return FakeRunner()

    monkeypatch.setattr(llm, "ask_structured", fake_agent_llm)
    monkeypatch.setattr(
        brain,
        "get_client",
        lambda: SimpleNamespace(beta=SimpleNamespace(messages=FakeMessages())),
    )

    app = run.create_root_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url=BASE_URL, timeout=10
        ) as http_client:
            http_client.brain_tools = brain_tools
            http_client.wave_one_calls = wave_one_calls
            http_client.bank_b_followed_wave_one = lambda: bank_b_followed_wave_one
            yield http_client


async def _start_and_diagnose(client):
    started = await client.post("/sessions")
    assert started.status_code == 201
    session_id = started.json()["session_id"]
    diagnosed = await client.post(f"/sessions/{session_id}/diagnosis")
    assert diagnosed.status_code == 200
    # 진단은 성립한 workflow 마다 카드를 준다 — 이 여정이 따라가는 것은 사기 카드다
    cards = diagnosed.json()["cards"]
    assert "fraud_emergency" in [item["card"]["workflow_id"] for item in cards]
    card = next(
        item["card"] for item in cards if item["card"]["workflow_id"] == "fraud_emergency"
    )
    assert card["transaction"]["occurred_at"][11:16] == "14:02"
    assert card["transaction"]["amount_krw"] == 4_980_000
    assert "498만원" in card["summary"]
    return session_id


async def _approve_and_dispatch(client, session_id, *, expected_delegations):
    approved = await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency", json={"choice": FRAUD_TYPE}
    )
    assert approved.status_code == 201
    mandate = await client.post(f"/sessions/{session_id}/mandate")
    assert mandate.status_code == 201
    dispatched = await client.post(f"/sessions/{session_id}/dispatch")
    assert dispatched.status_code == 202

    for _ in range(200):
        works = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
        delegation = [item for item in works if item["kind"] == "delegation"]
        if len(delegation) == expected_delegations and all(
            item["status"] != "in_progress" for item in delegation
        ):
            return works
        await asyncio.sleep(0.01)
    pytest.fail("위임 실행이 끝나지 않았다")


async def test_judge_journey_closes_the_loop_and_registration_changes_routing(client):
    session_id = await _start_and_diagnose(client)

    diagnosed_cards = (await client.get(f"/sessions/{session_id}/diagnosis")).json()["cards"]
    fraud_card = next(
        item
        for item in diagnosed_cards
        if item["card"]["workflow_id"] == "fraud_emergency"
    )
    assert fraud_card["work"]["status"] == "diagnosed"
    assert "fraud_emergency" in [
        event.detail["workflow_id"]
        for event in audit.list_events_of_type(session_id=session_id, type=audit.DIAGNOSED)
    ]

    before_registration = (
        await client.get(f"/sessions/{session_id}/consent-card?workflow_id=fraud_emergency")
    ).json()
    before_steps = {item["step_id"]: item for item in before_registration["steps"]}
    assert {"relief_claim", "relief_draft"} <= before_steps.keys()
    assert before_steps["suspend"]["binding"] == "pending"
    assert before_steps["suspend"]["role"]
    assert {item["step_id"]: item["code"] for item in before_registration["skipped"]}[
        "identity_block"
    ] == "not_found"
    assert audit.list_events_of_type(session_id=session_id, type=audit.ROUTED)
    assert audit.list_events_of_type(
        session_id=session_id, type=audit.DISCOVERY_PENDING
    )

    registered = await client.post(
        f"/sessions/{session_id}/registry",
        json={"card_url": f"{BASE_URL}/agents/credit-guard"},
    )
    assert registered.status_code == 201
    rejected = await client.post(
        f"/sessions/{session_id}/registry",
        json={"card_url": "https://untrusted.example/agent"},
    )
    assert rejected.status_code == 422
    assert rejected.json()["reason_code"]
    assert rejected.json()["reason"]

    consent_card = (await client.get(f"/sessions/{session_id}/consent-card?workflow_id=fraud_emergency")).json()
    assert "credit-guard" in {item["agent_id"] for item in consent_card["steps"]}
    for item in consent_card["steps"]:
        if item["binding"] != "resolved":
            continue
        agent = registry.get_agent(item["agent_id"], session_id=session_id)
        assert set(item["fields"]) == set(agent.policy.requires(item["capability"]))

    approved = await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency", json={"choice": FRAUD_TYPE}
    )
    assert approved.status_code == 201
    scope = approved.json()["scope"]
    assert scope["steps"] == consent_card["scope"]["steps"]
    assert audit.list_events_of_type(session_id=session_id, type=audit.CONSENT_GRANTED)
    issued = await client.post(f"/sessions/{session_id}/mandate")
    assert issued.status_code == 201
    assert issued.json()["grants"] == {
        item["step_id"]: item["capability"] for item in scope["steps"]
    }
    dispatched = await client.post(f"/sessions/{session_id}/dispatch")
    assert dispatched.status_code == 202
    for _ in range(200):
        works = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
        delegations = [item for item in works if item["kind"] == "delegation"]
        if len(delegations) == 4 and all(
            item["status"] != "in_progress" for item in delegations
        ):
            break
        await asyncio.sleep(0.01)
    else:
        pytest.fail("위임 실행이 끝나지 않았다")
    waves = {
        item["agent_id"]: item["detail"]["wave"]
        for item in works
        if item["kind"] == "delegation"
    }
    assert waves == {"bank-a": 0, "fss-relief": 0, "credit-guard": 0, "bank-b": 1}
    assert client.wave_one_calls == {"bank-a", "fss-relief"}
    assert client.bank_b_followed_wave_one() is True

    discovered = audit.list_events_of_type(
        session_id=session_id, type=audit.AGENT_DISCOVERED
    )[-1].detail
    assert discovered == {
        **discovered,
        "step_id": "suspend",
        "agent_id": "bank-b",
        "bound_by": "from_reply:relief_claim.fraud_account.bank",
    }
    relay = audit.list_events_of_type(
        session_id=session_id, type=audit.RELAY_STARTED
    )[-1].detail
    assert set(relay["carried"]) == {
        "requester_institution",
        "requester_receipt_number",
        "target_account.bank",
        "target_account.account_number",
    }
    assert relay["requester_institution"] == "은행A"

    waiting = next(item for item in works if item["status"] == "awaiting_input")
    inbox = (await client.get(f"/sessions/{session_id}/inbox")).json()["items"]
    request = next(item for item in inbox if item["type"] == "input_required")
    assert request["work_id"] == waiting["id"]
    assert request["needs"]["fields"] == ["address"]
    assert session.require_session(session_id).execution_state == "waiting_input"
    assert audit.list_events_of_type(session_id=session_id, type=audit.INPUT_REQUESTED)
    resumed = await client.post(
        f"/sessions/{session_id}/works/{waiting['id']}/resume", json={"approve": True}
    )
    assert resumed.status_code == 202
    for _ in range(200):
        works = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
        if all(item["status"] != "awaiting_input" for item in works):
            break
        await asyncio.sleep(0.01)

    filed = [item for item in works if item["kind"] == "delegation"]
    assert all(item["status"] == "filed" for item in filed), [
        (item["agent_id"], item["status"], item["detail"]) for item in filed
    ]
    assert all(
        item["detail"]["receipt_number"]
        for item in filed
        if item["agent_id"] != "fss-relief"
    )
    deadline = next(item for item in works if item["kind"] == "deadline")
    assert deadline["detail"]["spec_id"] == "T1"
    assert deadline["detail"]["days"] == 3
    assert deadline["detail"]["unit"] == "business_days"
    assert session.require_session(session_id).execution_state == "completed"
    assert audit.list_events_of_type(session_id=session_id, type=audit.CONSENT_EXTENDED)
    assert audit.list_events_of_type(session_id=session_id, type=audit.TASK_RESUMED)

    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM delegations WHERE session_id=? ORDER BY created_at", (session_id,)
        ).fetchall()
    assert len(rows) == 4
    assert all(row["state"] == "completed" and row["a2a_task_id"] for row in rows)
    scope_fields = {
        item["step_id"]: set(item["fields"])
        for item in consent.get_active_consent(session_id).scope["steps"]
    }
    for row in rows:
        sent = set(json.loads(row["sent_fields"]))
        assert sent <= scope_fields[row["step_id"]]
        agent = registry.get_agent(row["agent_id"], session_id=session_id)
        allowed = agent.policy.requires(row["capability_id"]) | agent.policy.optional(
            row["capability_id"]
        )
        assert sent <= allowed
        if row["agent_id"] != "credit-guard":
            assert "resident_registration_number" not in sent

    events = audit.list_events(session_id=session_id, limit=1000)
    forbidden_state = "AUTH" + "_REQUIRED"
    assert forbidden_state not in json.dumps(
        [event.detail for event in events], ensure_ascii=False
    )
    assert "110-999-000001" not in json.dumps(
        {
            "works": (await client.get(f"/sessions/{session_id}/works")).json(),
            "inbox": (await client.get(f"/sessions/{session_id}/inbox")).json(),
        },
        ensure_ascii=False,
    )

    planned = (await client.get(f"/sessions/{session_id}/brain/response-plan")).json()
    assert "완료 항목" in planned["plan"]
    assert "남은 항목" in planned["plan"]
    # 실제 brain 이 돌았다는 증거 — 세션 호출 예산이 줄고 읽기 도구만 전달됐다
    assert planned["llm_calls_remaining"] == session.LLM_CALL_LIMIT - 1
    assert client.brain_tools == brain.READ_TOOL_NAMES

    requests = (await client.get(f"/sessions/{session_id}/requests/bank-a")).json()["items"]
    assert len(requests) == 1
    assert set(requests[0]["fields"]) == {
        "claim_reason",
        "damage_detail",
        "damage_transfer.amount_krw",
        "damage_transfer.occurred_at",
        "victim_address",
        "victim_birth_date",
        "victim_contact",
        "victim_name",
    }
    acknowledged = await client.post(
        f"/sessions/{session_id}/requests/bank-a/{requests[0]['work_id']}/ack"
    )
    assert acknowledged.status_code == 200
    assert acknowledged.json()["status"] == "confirmed"
    refreshed = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
    assert next(item for item in refreshed if item["id"] == requests[0]["work_id"])[
        "status"
    ] == "confirmed"

    without_guard = await _start_and_diagnose(client)
    card = (await client.get(f"/sessions/{without_guard}/consent-card?workflow_id=fraud_emergency")).json()
    assert "credit-guard" not in {item["agent_id"] for item in card["steps"]}
    assert {item["step_id"]: item["code"] for item in card["skipped"]}[
        "identity_block"
    ] == "not_found"
    works_without_guard = await _approve_and_dispatch(
        client, without_guard, expected_delegations=3
    )
    assert "credit-guard" not in {
        item["agent_id"] for item in works_without_guard if item["kind"] == "delegation"
    }
