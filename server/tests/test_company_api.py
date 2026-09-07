"""기업 콘솔이 사용자 보드와 같은 Work·audit 스트림을 보는지 검증한다 (ADR-011)."""

import json

import httpx
import pytest
from fastapi import FastAPI

from server.mydata import create_mydata_app
from server.orchestrator import audit, registry, work
from server.orchestrator.main import create_orchestrator_app
from server.run import AGENT_MODULES

BASE_URL = "http://baton.test"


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


async def _start(client):
    response = await client.post("/sessions")
    assert response.status_code == 201
    return response.json()["session_id"]


def _filed_delegation(session_id: str, agent_id: str = "bank-a") -> work.Work:
    item = work.create_work(
        session_id=session_id,
        kind=work.WorkKind.DELEGATION,
        title="은행A — 피해구제 신청",
        status=work.WorkStatus.IN_PROGRESS,
        agent_id=agent_id,
        detail={"skill_id": "file_relief_claim", "result_type": "filing"},
    )
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DELEGATION_STARTED,
        work_id=item.id,
        detail={
            "agent_id": agent_id,
            "fields": ["victim_name", "victim_address", "damage_transfer.amount_krw"],
        },
    )
    return work.transition(
        item.id,
        work.WorkStatus.FILED,
        detail_patch={"receipt_number": "DEMO-A-001", "elapsed_ms": 42},
    )


async def test_registration_rejection_is_returned_as_a_visible_result_and_audited(client):
    session_id = await _start(client)

    response = await client.post(
        f"/sessions/{session_id}/registry",
        json={"card_url": "https://evil.example/agents/bank-a"},
    )

    assert response.status_code == 422
    assert response.json()["accepted"] is False
    assert response.json()["reason_code"] == "unlisted_host"
    assert response.json()["reason"]
    rejected = [
        event for event in audit.list_events(session_id=session_id)
        if event.type == audit.AGENT_REGISTRATION_REJECTED
    ]
    assert rejected[-1].detail["reason_code"] == "unlisted_host"


async def test_registry_list_marks_global_and_session_owned_agents(client):
    session_id = await _start(client)
    registered = await client.post(
        f"/sessions/{session_id}/registry",
        json={"card_url": f"{BASE_URL}/agents/credit-guard"},
    )
    assert registered.status_code == 201

    items = (await client.get(f"/sessions/{session_id}/registry")).json()["items"]

    assert {item["id"] for item in items} == {
        "bank-a", "bank-b", "fss-relief",
        "card-a", "card-b",
        "card-a-loan", "bank-a-loan", "savings-d-loan",
        "bank-c-deposit", "bank-a-deposit", "savings-d-deposit",
        "credit-guard",
    }
    assert next(item for item in items if item["id"] == "credit-guard")["scope"] == "session"
    assert all(item["scope"] == "global" for item in items if item["id"] != "credit-guard")
    assert all(item["skills"] for item in items)


async def test_request_inbox_exposes_field_paths_but_never_values(client):
    session_id = await _start(client)
    _filed_delegation(session_id)

    response = await client.get(f"/sessions/{session_id}/requests/bank-a")

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["fields"] == [
        "victim_name", "victim_address", "damage_transfer.amount_krw"
    ]
    assert item["status"] == "filed"
    assert item["receipt_number"] == "DEMO-A-001"
    assert item["elapsed_ms"] == 42
    rendered = json.dumps(response.json(), ensure_ascii=False)
    for secret in ("김도현", "서울특별시 강남구", "910417-1234567"):
        assert secret not in rendered


async def test_ack_updates_the_same_work_seen_on_the_user_board(client):
    session_id = await _start(client)
    filed = _filed_delegation(session_id)

    response = await client.post(
        f"/sessions/{session_id}/requests/bank-a/{filed.id}/ack"
    )

    assert response.status_code == 200
    board = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
    assert next(item for item in board if item["id"] == filed.id)["status"] == "confirmed"


async def test_ack_rejects_a_work_that_has_not_been_filed(client):
    session_id = await _start(client)
    item = work.create_work(
        session_id=session_id,
        kind=work.WorkKind.DELEGATION,
        title="은행A — 처리 중",
        status=work.WorkStatus.IN_PROGRESS,
        agent_id="bank-a",
        detail={},
    )
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DELEGATION_STARTED,
        work_id=item.id,
        detail={"agent_id": "bank-a", "fields": []},
    )

    response = await client.post(
        f"/sessions/{session_id}/requests/bank-a/{item.id}/ack"
    )

    assert response.status_code == 409
    assert response.json()["code"] == "invalid_transition"


async def test_company_stats_are_scoped_to_session_and_agent(client):
    session_id = await _start(client)
    other_session_id = await _start(client)
    _filed_delegation(session_id)
    _filed_delegation(other_session_id)
    other_agent = _filed_delegation(session_id, agent_id="bank-b")
    work.transition(other_agent.id, work.WorkStatus.CONFIRMED)

    stats = (await client.get(f"/sessions/{session_id}/stats/bank-a")).json()

    assert stats == {"agent_id": "bank-a", "total": 1, "by_status": {"filed": 1}}


async def test_user_work_label_distinguishes_an_fss_draft_from_a_filing(client):
    session_id = await _start(client)
    item = work.create_work(
        session_id=session_id,
        kind=work.WorkKind.DELEGATION,
        title="금융감독원 — 신청서 초안",
        status=work.WorkStatus.IN_PROGRESS,
        agent_id="fss-relief",
        detail={},
    )
    work.transition(
        item.id,
        work.WorkStatus.FILED,
        detail_patch={"result_type": "draft_received", "receipt_number": None},
    )

    board = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
    displayed = next(value for value in board if value["id"] == item.id)

    assert displayed["result_type"] == "draft_received"
    assert displayed["status_label"] == "초안 수령"


async def test_company_endpoints_reject_an_agent_from_another_session(client):
    owner_id = await _start(client)
    registered = await client.post(
        f"/sessions/{owner_id}/registry",
        json={"card_url": f"{BASE_URL}/agents/credit-guard"},
    )
    assert registered.status_code == 201
    outsider_id = await _start(client)

    responses = [
        await client.get(f"/sessions/{outsider_id}/requests/credit-guard"),
        await client.post(
            f"/sessions/{outsider_id}/requests/credit-guard/no-such-work/ack"
        ),
        await client.get(f"/sessions/{outsider_id}/stats/credit-guard"),
    ]

    assert [response.status_code for response in responses] == [404, 404, 404]
    assert {response.json()["code"] for response in responses} == {"agent_not_found"}


async def test_request_inbox_survives_a_long_audit_stream(client):
    session_id = await _start(client)
    # 감사 조회의 기본 상한(200건)보다 뒤에 도착한 위임도 요청함에 남아야 한다
    for index in range(250):
        audit.record(
            session_id=session_id,
            actor="hub",
            type="noise",
            detail={"index": index},
        )
    filed = _filed_delegation(session_id)

    items = (await client.get(f"/sessions/{session_id}/requests/bank-a")).json()["items"]
    stats = (await client.get(f"/sessions/{session_id}/stats/bank-a")).json()

    assert [item["work_id"] for item in items] == [filed.id]
    assert items[0]["fields"]
    assert stats["total"] == 1
