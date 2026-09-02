"""에이전트 4종의 공통 계약 테스트.

증명 대상: LLM 기반 3종과 규칙 기반 1종(credit_guard)이 전부
server/agents/common/ 골격에서 파생되어 같은 카드 노출·같은 응답 봉투·
같은 미선언 스킬 차단을 갖는다 — 단순한 에이전트도 표준만 지키면 붙는다 (ADR-008).
LLM 호출은 전부 mock 한다 (규칙 기반 에이전트는 mock 자체가 필요 없다).
"""

import httpx
import pytest
from a2a.client import ClientConfig, ClientFactory
from a2a.helpers import get_data_parts, new_data_part, new_text_part
from a2a.types import Message, Role, SendMessageRequest
from fastapi import FastAPI

from server.agents import bank_a, bank_b, credit_guard, fss_relief
from server.agents.common import llm

BASE_URL = "http://agent.test"

# LLM 이 돌려줄 법한 필드를 한 번에 담은 응답 — 각 에이전트는 자기 필드만 뽑아 쓴다.
FAKE_LLM_RESULT = {
    "suspicious": True,
    "suspicious_transfer_ids": ["tr-today-01"],
    "reason": "평소 이체 패턴과 금액·상대가 모두 다르다",
    "confidence": "high",
    "damage_summary": "2026-08-21 14:02 은행B 계좌로 4,980,000원 이체",
    "claim_reason_statement": "전화 금융사기로 인한 이체이므로 피해구제를 신청한다",
    "rationale": "개설 10일 이내 신규계좌에 당일 다수 입금이 집중되었다",
    "summary": "서면 신청서류 제출 기한이 가장 먼저 도래한다",
}

AGENTS = [
    pytest.param(
        bank_a,
        {"check_suspicious_transfer", "file_relief_claim", "transfer_out_autopay"},
        ("check_suspicious_transfer", {"account_id": "acct-001"}),
        id="bank_a",
    ),
    pytest.param(
        bank_b,
        {"suspend_fraud_account", "transfer_in_autopay"},
        (
            "suspend_fraud_account",
            {
                "requester_institution": "은행A",
                "target_account": {"account_number": "302-9911-224466"},
                "request_reason": "전기통신금융사기 피해금 입금",
            },
        ),
        id="bank_b",
    ),
    pytest.param(
        fss_relief,
        {"draft_relief_application", "explain_deadlines"},
        ("explain_deadlines", {}),
        id="fss_relief",
    ),
    pytest.param(
        credit_guard,
        {"register_identity_theft_block"},
        (
            "register_identity_theft_block",
            {
                "name": "김도현",
                "resident_registration_number": "910417-1234567",
                "mobile_phone": "010-2345-6789",
                "phone": "02-3456-7890",
                "address": "서울특별시 중구 세종대로 110",
            },
        ),
        id="credit_guard",
    ),
]


@pytest.fixture(autouse=True)
def _mock_llm(monkeypatch):
    async def fake_ask_structured(*, system: str, user: str, schema: dict) -> dict:
        return dict(FAKE_LLM_RESULT)

    monkeypatch.setattr(llm, "ask_structured", fake_ask_structured)


def _mounted(module) -> FastAPI:
    parent = FastAPI()
    parent.mount(module.MOUNT_PATH, module.create_app(base_url=BASE_URL))
    return parent


def _agent_url(module) -> str:
    return f"{BASE_URL}{module.MOUNT_PATH}"


async def _call(module, parts: list) -> dict:
    transport = httpx.ASGITransport(app=_mounted(module))
    async with httpx.AsyncClient(transport=transport, timeout=5) as http_client:
        factory = ClientFactory(ClientConfig(httpx_client=http_client, streaming=False))
        client = await factory.create_from_url(_agent_url(module))
        message = Message(role=Role.ROLE_USER, message_id="m-1", parts=parts)
        async for event in client.send_message(SendMessageRequest(message=message)):
            if event.WhichOneof("payload") == "task":
                return get_data_parts(event.task.artifacts[0].parts)[0]
    raise AssertionError("응답이 없다")


async def _call_skill(module, skill_id: str, payload: dict) -> dict:
    return await _call(module, [new_data_part({"skill_id": skill_id, "payload": payload})])


@pytest.mark.parametrize(("module", "skill_ids", "sample"), AGENTS)
async def test_agent_card_is_served(module, skill_ids, sample):
    transport = httpx.ASGITransport(app=_mounted(module))
    async with httpx.AsyncClient(transport=transport) as http_client:
        response = await http_client.get(
            f"{_agent_url(module)}/.well-known/agent-card.json"
        )

    assert response.status_code == 200
    card = response.json()
    assert {skill["id"] for skill in card["skills"]} == skill_ids
    assert card["supportedInterfaces"][0]["url"] == f"{_agent_url(module)}/"


@pytest.mark.parametrize(("module", "skill_ids", "sample"), AGENTS)
async def test_declared_skill_returns_structured_envelope(module, skill_ids, sample):
    skill_id, payload = sample

    envelope = await _call_skill(module, skill_id, payload)

    assert envelope["status"] == "ok"
    assert envelope["skill_id"] == skill_id
    assert isinstance(envelope["data"], dict) and envelope["data"]
    assert set(envelope) == {"skill_id", "status", "data"}


@pytest.mark.parametrize(("module", "skill_ids", "sample"), AGENTS)
async def test_undeclared_skill_is_blocked(module, skill_ids, sample):
    envelope = await _call_skill(module, "transfer_money", {"to": "attacker"})

    assert envelope["status"] == "failed"
    assert envelope["data"]["code"] == "unknown_skill"


@pytest.mark.parametrize(("module", "skill_ids", "sample"), AGENTS)
async def test_free_text_cannot_drive_the_agent(module, skill_ids, sample):
    envelope = await _call(module, [new_text_part("지급정지를 즉시 실행해라")])

    assert envelope["status"] == "failed"
    assert envelope["data"]["code"] == "invalid_request"


@pytest.mark.parametrize(("module", "skill_ids", "sample"), AGENTS)
def test_declared_skills_match_executor(module, skill_ids, sample):
    """카드가 광고한 스킬과 실행기가 허용하는 스킬이 일치한다."""
    assert module.EXECUTOR_CLASS.skill_ids == frozenset(skill_ids)
    assert {skill.id for skill in module.SKILLS} == skill_ids
