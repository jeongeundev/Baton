"""사용자 HTTP 인터페이스가 결정론적 게이트와 세션 격리를 보존하는지 검증한다."""

import json
from dataclasses import asdict
from datetime import date

import httpx
import pytest
from fastapi import FastAPI

from server.mydata import create_mydata_app
from server.orchestrator import audit, consent, registry, session, work, workflows
from server.orchestrator.main import DEMO_NOTICE, _ensure_user_tasks, create_orchestrator_app
from server.run import AGENT_MODULES

BASE_URL = "http://baton.test"
RESIDENT_REGISTRATION_NUMBER = "910417-1234567"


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


async def _start(client: httpx.AsyncClient) -> dict:
    response = await client.post("/sessions")
    assert response.status_code == 201
    return response.json()


async def _diagnose(client: httpx.AsyncClient, session_id: str) -> dict:
    response = await client.post(f"/sessions/{session_id}/diagnosis")
    assert response.status_code == 200
    return response.json()


async def test_user_can_reach_mandate_card_through_the_two_approval_flow(client):
    started = await _start(client)
    session_id = started["session_id"]
    assert started["profile"]["holder"]["name"] == "김*현"
    assert started["demo_notice"] == DEMO_NOTICE

    diagnosed = await _diagnose(client, session_id)
    # 진단은 성립한 workflow 마다 카드를 준다 — 여기서 따라가는 것은 사기 카드다
    fraud = next(
        item
        for item in diagnosed["cards"]
        if item["card"]["workflow_id"] == "fraud_emergency"
    )
    assert fraud["card"]["suspicious"] is True
    assert fraud["work"]["status_label"] == "진단됨"

    card = (await client.get(f"/sessions/{session_id}/consent-card?workflow_id=fraud_emergency")).json()
    assert card["scope"]["steps"] == card["steps"]
    assert {item["step_id"] for item in card["steps"]} >= {"relief_claim", "suspend"}
    approved = await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency",
        json={"choice": "prosecutor_impersonation"},
    )
    assert approved.status_code == 201

    issued = await client.post(f"/sessions/{session_id}/mandate")
    assert issued.status_code == 201
    mandate_card = issued.json()
    assert mandate_card["grants"] == {
        item["step_id"]: item["capability"] for item in approved.json()["scope"]["steps"]
    }
    assert mandate_card["expires_at"]

    session_view = (await client.get(f"/sessions/{session_id}")).json()
    assert session_view["llm_calls_remaining"] == session.LLM_CALL_LIMIT
    assert (await client.get(f"/sessions/{session_id}/diagnosis")).json() == diagnosed


async def test_mandate_without_consent_is_refused_with_a_reason(client):
    session_id = (await _start(client))["session_id"]

    response = await client.post(f"/sessions/{session_id}/mandate")

    assert response.status_code == 409
    assert response.json() == {"code": "no_consent", "reason": "착수 동의가 없다"}


async def test_client_cannot_widen_the_server_built_consent_scope(client):
    session_id = (await _start(client))["session_id"]
    await _diagnose(client, session_id)
    expected = (await client.get(f"/sessions/{session_id}/consent-card?workflow_id=fraud_emergency")).json()["scope"]

    response = await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency",
        json={
            "choice": "loan_impersonation",
            "scope": {"agents": ["evil-agent"], "grants": {"evil-agent": ["steal"]}},
        },
    )

    assert response.status_code == 201
    stored_scope = consent.get_active_consent(session_id).scope
    assert response.json()["scope"] == stored_scope
    assert {key: stored_scope[key] for key in expected} == expected
    assert stored_scope["choice"] == "loan_impersonation"


async def test_sessions_cannot_read_each_others_user_data(client):
    first = (await _start(client))["session_id"]
    second = (await _start(client))["session_id"]
    await _diagnose(client, first)

    assert (await client.get(f"/sessions/{second}/works")).json()["items"] == []
    assert audit.list_events(session_id=second)
    diagnosis = await client.get(f"/sessions/{second}/diagnosis")
    assert diagnosis.status_code == 404
    rendered = json.dumps(
        {
            "works": (await client.get(f"/sessions/{second}/works")).json(),
            "events": [asdict(item) for item in audit.list_events(session_id=second)],
        },
        ensure_ascii=False,
    )
    assert first not in rendered


async def test_unknown_session_and_situation_are_client_errors(client):
    assert (await client.get("/sessions/missing")).status_code == 404
    session_id = (await _start(client))["session_id"]

    response = await client.get(
        f"/sessions/{session_id}/consent-card", params={"workflow_id": "unknown"}
    )

    assert response.status_code == 400
    assert response.json()["code"] == "unknown_workflow"


async def test_inbox_contains_only_items_that_need_user_judgment(client):
    session_id = (await _start(client))["session_id"]
    await _diagnose(client, session_id)

    before = (await client.get(f"/sessions/{session_id}/inbox")).json()["items"]
    assert [item["type"] for item in before] == ["consent"]

    await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency",
        json={"choice": "acquaintance_impersonation"},
    )
    after = (await client.get(f"/sessions/{session_id}/inbox")).json()["items"]
    assert {item["type"] for item in after} == {"mandate", "police_report"}

    police = next(item for item in after if item["type"] == "police_report")
    filed = await client.post(
        f"/sessions/{session_id}/report-number",
        json={"work_id": police["work_id"], "report_number": "2026-112-001"},
    )
    assert filed.status_code == 200
    assert filed.json()["status"] == "filed"


async def test_inbox_excludes_a_deadline_after_it_has_been_filed(client):
    session_id = (await _start(client))["session_id"]
    deadline = work.create_deadline_work(
        session_id=session_id, spec_id="T1", basis_date=date(2026, 8, 24)
    )
    assert "deadline" in {
        item["type"]
        for item in (await client.get(f"/sessions/{session_id}/inbox")).json()["items"]
    }

    work.transition(deadline.id, work.WorkStatus.FILED)

    assert "deadline" not in {
        item["type"]
        for item in (await client.get(f"/sessions/{session_id}/inbox")).json()["items"]
    }


async def test_public_responses_never_expose_resident_registration_number(client):
    session_id = (await _start(client))["session_id"]
    await _diagnose(client, session_id)
    await client.get(f"/sessions/{session_id}/consent-card?workflow_id=fraud_emergency")
    paths = [
        f"/sessions/{session_id}",
        f"/sessions/{session_id}/diagnosis",
        f"/sessions/{session_id}/works",
        f"/sessions/{session_id}/inbox",
        "/meta",
    ]

    for path in paths:
        response = await client.get(path)
        assert response.status_code == 200
        assert RESIDENT_REGISTRATION_NUMBER not in response.text
    assert RESIDENT_REGISTRATION_NUMBER not in json.dumps(
        [asdict(item) for item in audit.list_events(session_id=session_id)],
        ensure_ascii=False,
    )


async def test_meta_contains_the_permanent_demo_notice(client):
    response = await client.get("/meta")

    assert response.status_code == 200
    assert response.json()["demo_notice"] == DEMO_NOTICE


async def test_consent_refuses_a_situation_the_card_refused(client):
    session_id = (await _start(client))["session_id"]
    await client.post(f"/sessions/{session_id}/diagnosis")

    card = await client.get(
        f"/sessions/{session_id}/consent-card", params={"workflow_id": "unknown"}
    )
    granted = await client.post(
        f"/sessions/{session_id}/consent",
        params={"workflow_id": "unknown"},
        json={"choice": "prosecutor_impersonation"},
    )

    assert card.status_code == 400
    assert granted.status_code == 400
    assert granted.json()["code"] == "unknown_workflow"


def _declaring_a_police_task(workflow_id: str) -> workflows.WorkflowDef:
    return workflows.WorkflowDef(
        id=workflow_id,
        title=workflow_id,
        trigger=lambda _: None,
        steps=(
            workflows.Step(
                "one", "file_relief_claim", workflows.Bind.any(), "", lambda _: {}
            ),
        ),
        user_tasks=(
            workflows.UserTask(
                kind="police_report", title=f"{workflow_id} 신고", detail={}
            ),
        ),
    )


async def test_user_tasks_are_created_once_per_workflow(client):
    """멱등 키가 kind 뿐이면 두 번째 workflow 가 선언한 같은 종류의 할 일이 조용히 사라진다."""
    session_id = (await _start(client))["session_id"]

    _ensure_user_tasks(session_id, _declaring_a_police_task("first"))
    _ensure_user_tasks(session_id, _declaring_a_police_task("first"))
    _ensure_user_tasks(session_id, _declaring_a_police_task("second"))

    tasks = [
        item
        for item in work.list_works(session_id)
        if item.kind is work.WorkKind.POLICE_REPORT
    ]
    assert sorted(item.workflow_id for item in tasks) == ["first", "second"]
