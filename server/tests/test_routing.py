"""에이전트 선별(server/orchestrator/routing.py) 검증 — CLAUDE.md 의 브로드캐스트 금지.

증명 대상은 넷이다.
(1) 위임 대상은 등록된 에이전트 중 플레이북이 지목한 것뿐이다 — 미등록은 선별되지 않는다.
(2) 등록돼 있어도 카드가 광고하지 않은 스킬은 선별되지 않는다 (허브가 능력을 가정하지 않는다).
(3) credit-guard 를 등록하면 대응 항목이 늘어난다 — 등록의 효과가 눈에 보인다 (ADR-008·011).
(4) 선별 이유와 제외 사유가 감사 로그에 남는다.
"""

import httpx
import pytest

from server.orchestrator import audit, registry, routing
from server.run import create_root_app

BASE_URL = "http://baton.test"
SESSION_ID = "s-1"
CREDIT_GUARD_URL = f"{BASE_URL}/agents/credit-guard"


@pytest.fixture(autouse=True)
def base_url(monkeypatch):
    monkeypatch.setenv(registry.BASE_URL_ENV, BASE_URL)


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=create_root_app())
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, timeout=10) as http_client:
        yield http_client


@pytest.fixture
async def seeded(client):
    """데모 시작 상태 — 은행A·은행B·금감원만 등록돼 있다."""
    await registry.seed_registry(base_url=BASE_URL, http_client=client)
    return client


def _routed_details() -> list[dict]:
    return [
        event.detail
        for event in audit.list_events(session_id=SESSION_ID)
        if event.type == audit.ROUTED
    ]


async def test_selects_only_the_registered_agents_the_playbook_names(seeded):
    result = routing.select_agents(session_id=SESSION_ID)

    assert [selection.agent_id for selection in result.selected] == [
        "bank-a",
        "fss-relief",
        "bank-b",
    ]
    assert [skipped["agent_id"] for skipped in result.skipped] == ["credit-guard"]
    assert result.skipped[0]["code"] == "not_registered"


async def test_every_selection_carries_its_skill_reason_and_agent(seeded):
    result = routing.select_agents(session_id=SESSION_ID)

    bank_a = next(s for s in result.selected if s.agent_id == "bank-a")
    assert bank_a.skill_id == "file_relief_claim"
    assert "법 제3조제1항" in bank_a.reason
    # 위임에 필요한 통신 주소는 선별 결과가 들고 온다 — dispatch 가 다시 조회하지 않는다
    assert bank_a.agent.rpc_url == f"{BASE_URL}/agents/bank-a/"


async def test_bank_b_waits_for_bank_a(seeded):
    """입금은행에 요청하는 주체는 피해자가 아니라 송금은행이다 (법 제3조제4항, ADR-014)."""
    result = routing.select_agents(session_id=SESSION_ID)

    bank_b = next(s for s in result.selected if s.agent_id == "bank-b")
    assert bank_b.depends_on == "bank-a"
    assert all(s.depends_on is None for s in result.selected if s.agent_id != "bank-b")


async def test_registering_credit_guard_adds_a_response_item(seeded):
    """등록의 효과 — 심사자가 등록하면 대응 항목이 하나 늘어난다."""
    before = routing.select_agents(session_id=SESSION_ID)
    assert len(before.selected) == 3

    await registry.register_agent(
        card_url=CREDIT_GUARD_URL,
        registered_by="corp",
        session_id=SESSION_ID,
        http_client=seeded,
    )
    after = routing.select_agents(session_id=SESSION_ID)

    assert len(after.selected) == 4
    assert after.skipped == []
    credit_guard = next(s for s in after.selected if s.agent_id == "credit-guard")
    # 규칙 기반 에이전트다 — 정형 payload 만 보낸다 (ADR-008)
    assert credit_guard.structured_only is True
    assert all(s.structured_only is False for s in after.selected if s.agent_id != "credit-guard")


async def test_registered_credit_guard_is_not_routed_for_another_session(seeded):
    await registry.register_agent(
        card_url=CREDIT_GUARD_URL,
        registered_by="corp",
        session_id=SESSION_ID,
        http_client=seeded,
    )

    result = routing.select_agents(session_id="s-2")

    assert [selection.agent_id for selection in result.selected] == [
        "bank-a",
        "fss-relief",
        "bank-b",
    ]
    assert result.skipped[0]["agent_id"] == "credit-guard"
    assert result.skipped[0]["code"] == "not_registered"


async def test_audit_records_both_the_reasons_and_the_exclusions(seeded):
    routing.select_agents(session_id=SESSION_ID)

    details = _routed_details()
    assert len(details) == 1
    detail = details[0]
    assert detail["situation"] == "fraud_emergency"
    assert {selected["agent_id"] for selected in detail["selected"]} == {
        "bank-a",
        "fss-relief",
        "bank-b",
    }
    assert all(selected["reason"] for selected in detail["selected"])
    assert detail["skipped"] == [
        {
            "agent_id": "credit-guard",
            "skill_id": "register_identity_theft_block",
            "code": "not_registered",
            "reason": detail["skipped"][0]["reason"],
        }
    ]
    assert detail["skipped"][0]["reason"]


async def test_skips_a_skill_the_card_does_not_declare(seeded, monkeypatch):
    """카드가 광고하지 않은 능력을 허브가 가정하면 안 된다."""
    monkeypatch.setitem(
        routing.PLAYBOOKS,
        "fraud_emergency",
        (
            routing.RoutingRule(
                agent_id="bank-a", skill_id="print_money", reason="카드에 없는 스킬"
            ),
        ),
    )

    result = routing.select_agents(session_id=SESSION_ID)

    assert result.selected == []
    assert result.skipped[0]["code"] == "skill_not_declared"
    assert result.skipped[0]["agent_id"] == "bank-a"
