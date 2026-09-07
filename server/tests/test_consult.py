"""상담 협업(server/orchestrator/consult.py) 검증.

에이전트 호출은 mock 이 아니라 마운트된 실제 카드 상담 AI 로 나가고, LLM 만 monkeypatch 한다.

증명 대상:
(1) 질의는 라우터가 고른 기관에만 나간다 — Workspace 에 담아 둔 전체로 퍼지지 않는다.
(2) 라우터가 지어낸 기관 id 는 버린다 — 등록된 상담 AI 만 대상이 된다.
(3) 각 기관이 받는 필드는 그 기관이 선언한 정책의 교집합뿐이고, 차단된 필드는 기록에 남는다.
(4) 사용자 입력이 바뀌면 각 기관에 실제로 넘어가는 요청이 바뀐다 — 저장된 결과 재생이 아니다.
(5) 비교는 각 기관이 돌려준 응답만 근거로 한다.
(6) 상담은 위임장 없이 수행된다 — 실행 권한이 없는 서비스에 실행 승인을 요구하지 않는다.
"""

import json
from types import SimpleNamespace

import httpx
import pytest

from server import run
from server.agents import (
    bank_a_deposit,
    bank_a_loan,
    bank_c_deposit,
    card_a,
    card_a_loan,
    card_b,
    card_c,
    savings_d_deposit,
    savings_d_loan,
)
from server.agents.common import advisor, llm
from server.orchestrator import audit, brain, consult, mandate, registry

CARD = advisor.CARD.capability_id
LOAN = advisor.LOAN.capability_id
DEPOSIT = advisor.DEPOSIT.capability_id

BASE_URL = "http://baton.test"
TRAVEL = "해외여행에 좋은 신용카드를 찾고 싶다. 연회비는 3만원 이하."

# 데모 시작 상태에 등록돼 있는 상담 AI. 영역마다 여러 회사가 서고, 카드의 C은행만 빠져 있다
# (심사자가 직접 등록해 "등록의 효과"를 본다).
ADVISORS = (
    "card-a",
    "card-b",
    "card-a-loan",
    "bank-a-loan",
    "savings-d-loan",
    "bank-c-deposit",
    "bank-a-deposit",
    "savings-d-deposit",
)


class Probe:
    """각 상담 AI 가 실제로 받은 payload 를 기록한다."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def agents(self) -> list[str]:
        return [agent_id for agent_id, _ in self.calls]

    def payload_for(self, agent_id: str) -> dict:
        return next(payload for item, payload in self.calls if item == agent_id)


def _advice(catalog: list[dict], constraints: dict) -> dict:
    """조건에 맞는 상품을 카탈로그에서 고르는 결정론적 가짜 상담사.

    조건이 바뀌면 고르는 상품도 바뀌어야 (4)를 실제로 검증할 수 있다.
    """
    limit = constraints.get("annual_fee_max_krw")
    focus = constraints.get("benefit_focus") or "overseas"
    tag = "mileage" if "마일" in focus else "overseas"
    picked = [
        item
        for item in catalog
        if (limit is None or item["annual_fee_krw"] <= limit) and tag in item["benefit_tags"]
    ]
    return {
        "matched": bool(picked),
        "recommendations": [
            {
                "product_id": item["product_id"],
                "match_reason": f"연회비 {item['annual_fee_krw']}원",
                "highlights": item["benefits"][:1],
            }
            for item in picked
        ],
        "advice": "조건에 맞는 상품을 추렸다",
        "no_match_reason": None if picked else "조건에 맞는 상품이 없다",
    }


@pytest.fixture
def probe(monkeypatch) -> Probe:
    instrument = Probe()
    for agent_id, module in (
        ("card-a", card_a),
        ("card-b", card_b),
        ("card-c", card_c),
        ("card-a-loan", card_a_loan),
        ("bank-a-loan", bank_a_loan),
        ("savings-d-loan", savings_d_loan),
        ("bank-c-deposit", bank_c_deposit),
        ("bank-a-deposit", bank_a_deposit),
        ("savings-d-deposit", savings_d_deposit),
    ):
        original = module.EXECUTOR_CLASS.handle

        def wrapped(self, skill_id, payload, prior=None, *, _id=agent_id, _original=original):
            instrument.calls.append((_id, payload))
            return _original(self, skill_id, payload, prior)

        monkeypatch.setattr(module.EXECUTOR_CLASS, "handle", wrapped)
    return instrument


@pytest.fixture
def fake_brain(monkeypatch) -> SimpleNamespace:
    """라우팅 계획을 테스트가 큐에 넣어 주입한다. 비교에 넘어간 입력도 기록한다."""
    state = SimpleNamespace(
        plans=[], matches=[], compared=[], answer="세 곳의 결과를 비교했다"
    )

    async def plan_consult(
        *, session_id, message, candidates, constraints, constraint_fields, history
    ):
        state.plans.append({"constraint_fields": constraint_fields})
        return state.queued_plans.pop(0)

    async def match_capability(*, session_id, goal, catalog):
        state.matches.append({"goal": goal, "catalog": catalog})
        return state.queued_matches.pop(0)

    state.queued_plans = []
    state.queued_matches = []
    monkeypatch.setattr(brain, "match_capability", match_capability)

    async def compare_advice(*, session_id, question, responses):
        state.compared.append({"question": question, "responses": responses})
        return brain.BrainResult(text=state.answer, llm_calls_remaining=7)

    monkeypatch.setattr(brain, "plan_consult", plan_consult)
    monkeypatch.setattr(brain, "compare_advice", compare_advice)
    return state


@pytest.fixture
async def hub(monkeypatch, probe, fake_brain):
    """세션까지 끝난 허브. 레지스트리는 데모 시작 상태(카드 상담 AI 는 A·B 두 곳)다."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv(run.BASE_URL_ENV, BASE_URL)

    async def fake_llm(*, system, user, schema):
        request = json.loads(user)
        return _advice(request["catalog"], request["constraints"])

    monkeypatch.setattr(llm, "ask_structured", fake_llm)

    app = run.create_root_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url=BASE_URL, timeout=10
        ) as client:
            session_id = (await client.post("/sessions")).json()["session_id"]
            yield SimpleNamespace(
                client=client, session_id=session_id, probe=probe, brain=fake_brain
            )


def _plan(*targets: str, action: str = "query", goal: str = TRAVEL, **constraints) -> dict:
    return {
        "action": action,
        "goal": goal,
        "targets": list(targets),
        "constraints": {
            "annual_fee_max_krw": constraints.get("annual_fee_max_krw"),
            "benefit_focus": constraints.get("benefit_focus"),
            "card_type": constraints.get("card_type"),
        },
        "reason": "테스트 라우팅",
    }


async def _ask(hub, message: str, *, thread_id: str, agent_ids: list[str] | None = None):
    return await consult.ask(
        session_id=hub.session_id,
        thread_id=thread_id,
        message=message,
        agent_ids=agent_ids,
        http_client=hub.client,
    )


# ── 후보 구성 ──────────────────────────────────────────────────────────────


def test_상담_AI_후보는_등록된_기관에서만_온다(hub):
    advisors = consult.available_advisors(session_id=hub.session_id)

    assert {item.agent_id for item in advisors} == set(ADVISORS)


def test_영역을_주면_그_영역을_담당하는_곳만_돌려준다(hub):
    cards = consult.available_advisors(session_id=hub.session_id, capability_id=CARD)

    assert {item.agent_id for item in cards} == {"card-a", "card-b"}


def test_같은_기관도_영역이_다르면_다른_AI_로_선다(hub):
    advisors = consult.available_advisors(session_id=hub.session_id)
    a카드 = [item for item in advisors if item.institution == "A카드"]

    assert {item.capability_id for item in a카드} == {CARD, LOAN}


def test_등록되지_않은_기관은_Workspace_에_담을_수_없다(hub):
    with pytest.raises(consult.ConsultError) as error:
        consult.open_thread(
            session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-c"]
        )

    assert error.value.code == "agent_not_available"


def test_실행형_에이전트는_상담_후보가_아니다(hub):
    with pytest.raises(consult.ConsultError) as error:
        consult.open_thread(
            session_id=hub.session_id, capability_id=CARD, agent_ids=["bank-a"]
        )

    assert error.value.code == "agent_not_available"


def test_다른_영역의_AI_는_그_스레드에_담기지_않는다(hub):
    """카드 상담 스레드에 대출 AI 가 끼면 조건 어휘가 섞이고 비교 기준도 사라진다."""
    with pytest.raises(consult.ConsultError) as error:
        consult.open_thread(
            session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a-loan"]
        )

    assert error.value.code == "agent_not_available"


def test_실행_capability_로는_상담_스레드를_열_수_없다(hub):
    with pytest.raises(consult.ConsultError) as error:
        consult.open_thread(
            session_id=hub.session_id, capability_id="file_relief_claim", agent_ids=[]
        )

    assert error.value.code == "capability_not_consultable"


# ── 목적 → 능력 → 기관 매칭 ────────────────────────────────────────────────


def _match(capability: str, *, matched: bool = True, goal: str = TRAVEL) -> dict:
    return {
        "matched": matched,
        "capability_id": capability,
        "goal": goal,
        "reason": "테스트 매칭",
    }


async def test_목적에_맞는_능력을_가진_기관만_추천한다(hub):
    hub.brain.queued_matches.append(_match(CARD))

    found = await consult.match(session_id=hub.session_id, goal=TRAVEL)

    assert found.matched
    assert found.capability_id == CARD
    assert {item.agent_id for item in found.recommended} == {"card-a", "card-b"}
    # 빠진 이유가 함께 나와야 선별이 실제로 일어났음이 확인된다
    excluded = {item.agent_id: reason for item, reason in found.not_recommended}
    assert set(excluded) == set(ADVISORS) - {"card-a", "card-b"}
    assert all(excluded.values())


async def test_같은_기관이라도_영역이_다르면_빠진다(hub):
    hub.brain.queued_matches.append(_match(CARD))

    found = await consult.match(session_id=hub.session_id, goal=TRAVEL)

    assert "card-a" in {item.agent_id for item in found.recommended}
    assert "card-a-loan" in {item.agent_id for item, _ in found.not_recommended}


async def test_매칭에는_능력_목록만_넘긴다(hub):
    """등록 기관 목록을 프롬프트에 넣지 않는다 — 등록이 늘어도 프롬프트는 능력 수만큼이다."""
    hub.brain.queued_matches.append(_match(CARD))

    await consult.match(session_id=hub.session_id, goal=TRAVEL)

    catalog = hub.brain.matches[0]["catalog"]
    assert {item["capability_id"] for item in catalog} == {CARD, LOAN, DEPOSIT}
    assert "card-a" not in json.dumps(catalog, ensure_ascii=False)


async def test_모델이_지어낸_능력은_버린다(hub):
    hub.brain.queued_matches.append(_match("없는-능력"))

    found = await consult.match(session_id=hub.session_id, goal=TRAVEL)

    assert found.matched is False
    assert found.capability_id is None
    assert found.recommended == []


async def test_맞는_능력이_없으면_추천하지_않는다(hub):
    hub.brain.queued_matches.append(_match("", matched=False))

    found = await consult.match(session_id=hub.session_id, goal="달나라 여행 상품")

    assert found.matched is False
    assert found.recommended == []
    assert len(found.not_recommended) == len(ADVISORS)


async def test_매칭_결과가_감사에_남는다(hub):
    hub.brain.queued_matches.append(_match(CARD))

    await consult.match(session_id=hub.session_id, goal=TRAVEL)

    matched = next(
        item
        for item in audit.list_events(session_id=hub.session_id)
        if item.type == audit.CONSULT_MATCHED
    )
    assert matched.detail["capability"] == CARD
    assert sorted(matched.detail["recommended"]) == ["card-a", "card-b"]
    assert sorted(matched.detail["not_recommended"]) == sorted(
        set(ADVISORS) - {"card-a", "card-b"}
    )


# ── 선별 위임 ──────────────────────────────────────────────────────────────


async def test_질의는_라우터가_고른_기관에만_나간다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-b"])
    hub.brain.queued_plans.append(_plan("card-a", annual_fee_max_krw=30000))

    turn = await _ask(hub, TRAVEL, thread_id=thread.id)

    assert hub.probe.agents() == ["card-a"]
    assert [item["agent_id"] for item in turn.responses] == ["card-a"]


async def test_라우터가_지어낸_기관은_버린다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-b"])
    hub.brain.queued_plans.append(_plan("card-a", "존재하지-않는-기관", annual_fee_max_krw=30000))

    turn = await _ask(hub, TRAVEL, thread_id=thread.id)

    assert hub.probe.agents() == ["card-a"]
    assert [item["agent_id"] for item in turn.responses] == ["card-a"]


async def test_Workspace_에_없는_기관에는_질의하지_않는다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a"])
    hub.brain.queued_plans.append(_plan("card-a", "card-b", annual_fee_max_krw=30000))

    await _ask(hub, TRAVEL, thread_id=thread.id)

    assert hub.probe.agents() == ["card-a"]


async def test_기관을_빼면_다음_턴에_호출되지_않는다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-b"])
    hub.brain.queued_plans.append(_plan("card-a", "card-b", annual_fee_max_krw=30000))
    hub.brain.queued_plans.append(_plan("card-a", annual_fee_max_krw=30000))

    await _ask(hub, TRAVEL, thread_id=thread.id)
    hub.probe.calls.clear()
    await _ask(hub, "B카드는 빼고 다시 찾아줘", thread_id=thread.id)

    assert hub.probe.agents() == ["card-a"]


# ── 데이터 경계 ────────────────────────────────────────────────────────────


async def test_기관이_받지_않는_필드는_차단되고_기록에_남는다(hub):
    """C은행은 카드 종류를 정책에 선언하지 않았다 — 그 필드는 이 기관에 나가지 않는다."""
    registered = await hub.client.post(
        f"/sessions/{hub.session_id}/registry",
        json={"card_url": f"{BASE_URL}/agents/card-c"},
    )
    assert registered.status_code == 201
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-c"])
    hub.brain.queued_plans.append(
        _plan("card-a", "card-c", annual_fee_max_krw=30000, card_type="credit")
    )

    turn = await _ask(hub, TRAVEL, thread_id=thread.id)

    assert "card_type" in hub.probe.payload_for("card-a")["constraints"]
    assert "card_type" not in hub.probe.payload_for("card-c").get("constraints", {})
    blocked = {item["agent_id"]: item["blocked_fields"] for item in turn.responses}
    assert blocked["card-c"] == ["constraints.card_type"]
    assert blocked["card-a"] == []


async def test_각_기관은_자기_상품만_검토한_결과를_돌려준다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-b"])
    hub.brain.queued_plans.append(_plan("card-a", "card-b", annual_fee_max_krw=30000))

    turn = await _ask(hub, TRAVEL, thread_id=thread.id)

    reviewed = {item["agent_id"]: set(item["data"]["reviewed_product_ids"]) for item in turn.responses}
    assert all(item.startswith("A-") for item in reviewed["card-a"])
    assert all(item.startswith("B-") for item in reviewed["card-b"])
    assert reviewed["card-a"] & reviewed["card-b"] == set()


# ── 입력이 결과를 바꾼다 ───────────────────────────────────────────────────


async def test_조건이_바뀌면_기관이_받는_요청도_결과도_바뀐다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a"])
    hub.brain.queued_plans.append(_plan("card-a", annual_fee_max_krw=30000))
    hub.brain.queued_plans.append(_plan("card-a", goal="연회비 제한 없이 해외 카드"))

    limited = await _ask(hub, TRAVEL, thread_id=thread.id)
    unlimited = await _ask(hub, "연회비 제한 없애줘", thread_id=thread.id)

    first, second = (hub.probe.payload_for("card-a"), hub.probe.calls[-1][1])
    assert first["constraints"]["annual_fee_max_krw"] == 30000
    assert "annual_fee_max_krw" not in second.get("constraints", {})
    picked = [
        {item["product_id"] for item in turn.responses[0]["data"]["recommendations"]}
        for turn in (limited, unlimited)
    ]
    assert picked[0] < picked[1]


# ── 종합 ───────────────────────────────────────────────────────────────────


async def test_비교는_기관이_돌려준_응답만_근거로_한다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-b"])
    hub.brain.queued_plans.append(_plan("card-a", "card-b", annual_fee_max_krw=30000))

    turn = await _ask(hub, TRAVEL, thread_id=thread.id)

    assert turn.comparison == "세 곳의 결과를 비교했다"
    compared = hub.brain.compared[0]["responses"]
    assert {item["agent_id"] for item in compared} == {"card-a", "card-b"}
    # 비교에 넘어가는 것은 각 기관이 반환한 추천뿐이다 — 카탈로그 전체가 아니다
    assert all("catalog" not in json.dumps(item, ensure_ascii=False) for item in compared)


def test_비교_입력은_도메인이_달라도_같은_표시_계약을_따른다():
    """상세 필드는 도메인마다 다르다(연회비·금리·만기) — 비교 입력을 카드 필드로 고정하면
    대출·예적금 응답이 둘 이상 모이는 순간 종합이 깨진다."""

    def response(module) -> dict:
        product = module.CATALOG["products"][0]
        return {
            "agent_id": "x",
            "institution": module.INSTITUTION,
            "data": {
                "matched": True,
                "advice": "",
                "no_match_reason": None,
                "recommendations": [
                    {**product, "match_reason": "이유", "highlights": ["근거"]}
                ],
            },
        }

    for module in (card_a, card_a_loan, bank_a_loan, bank_c_deposit, savings_d_deposit):
        [compared] = consult._for_comparison([response(module)])
        [recommended] = compared["recommendations"]
        assert set(recommended) == {
            "product_id",
            "name",
            "headline",
            "benefits",
            "match_reason",
            "highlights",
        }, module.NAME


async def test_비교만_요청하면_기관에_다시_묻지_않는다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-b"])
    hub.brain.queued_plans.append(_plan("card-a", "card-b", annual_fee_max_krw=30000))
    hub.brain.queued_plans.append(_plan(action="compare"))

    await _ask(hub, TRAVEL, thread_id=thread.id)
    hub.probe.calls.clear()
    turn = await _ask(hub, "두 결과를 비교해줘", thread_id=thread.id)

    assert hub.probe.agents() == []
    assert turn.comparison
    # 비교 대상은 직전 턴에서 받은 응답이다
    assert {item["agent_id"] for item in hub.brain.compared[-1]["responses"]} == {"card-a", "card-b"}


# ── 기록·복구 ──────────────────────────────────────────────────────────────


async def test_턴이_쌓이고_스레드로_복구된다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-b"])
    hub.brain.queued_plans.append(_plan("card-a", "card-b", annual_fee_max_krw=30000))
    hub.brain.queued_plans.append(_plan("card-a"))

    await _ask(hub, TRAVEL, thread_id=thread.id)
    await _ask(hub, "A카드만 다시 보여줘", thread_id=thread.id)

    turns = consult.list_turns(thread.id)
    assert [item.seq for item in turns] == [1, 2]
    assert [item.message for item in turns] == [TRAVEL, "A카드만 다시 보여줘"]
    assert consult.get_thread(thread.id, session_id=hub.session_id).agent_ids == ["card-a", "card-b"]


async def test_감사에_라우팅_근거와_전달_필드가_남는다(hub):
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a", "card-b"])
    hub.brain.queued_plans.append(_plan("card-a", annual_fee_max_krw=30000))

    await _ask(hub, TRAVEL, thread_id=thread.id)

    events = audit.list_events(session_id=hub.session_id)
    routed = next(item for item in events if item.type == audit.ROUTED)
    assert routed.detail["selected"] == ["card-a"]
    assert routed.detail["reason"]
    started = next(item for item in events if item.type == audit.DELEGATION_STARTED)
    assert started.detail["agent_id"] == "card-a"
    assert "goal" in started.detail["fields"]
    assert next(item for item in events if item.type == audit.DELEGATION_SUCCEEDED)


async def test_상담은_위임장_없이_수행된다(hub):
    """실행 권한이 없는 서비스에 실행 승인을 요구하지 않는다."""
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a"])
    hub.brain.queued_plans.append(_plan("card-a", annual_fee_max_krw=30000))

    turn = await _ask(hub, TRAVEL, thread_id=thread.id)

    assert mandate.get_active_mandate(hub.session_id) is None
    assert turn.responses[0]["status"] == "ok"


async def test_상담_AI_에게는_실행_capability_를_요구하지_않는다(hub):
    agent = registry.get_agent("card-a", session_id=hub.session_id)

    assert agent.policy.declares(CARD)
    assert not any(
        skill["id"] != CARD for skill in agent.skills
    )


# ── HTTP 인터페이스 ────────────────────────────────────────────────────────


async def test_상담_후보_목록은_각_기관이_받는_필드까지_밝힌다(hub):
    body = (await hub.client.get(f"/sessions/{hub.session_id}/consult/advisors")).json()

    assert {item["agent_id"] for item in body["items"]} == set(ADVISORS)
    first = next(item for item in body["items"] if item["agent_id"] == "card-a")
    assert first["capability"]["can_execute"] is False
    assert "goal" in first["accepts"]

    cards = (
        await hub.client.get(
            f"/sessions/{hub.session_id}/consult/advisors?capability_id={CARD}"
        )
    ).json()
    assert {item["agent_id"] for item in cards["items"]} == {"card-a", "card-b"}


async def test_목적을_보내면_추천_조합과_빠진_이유가_돌아온다(hub):
    hub.brain.queued_matches.append(_match(CARD))

    body = (
        await hub.client.post(
            f"/sessions/{hub.session_id}/consult/match", json={"goal": TRAVEL}
        )
    ).json()

    assert body["matched"] is True
    assert body["capability"]["id"] == CARD
    assert {item["agent_id"] for item in body["recommended"]} == {"card-a", "card-b"}
    excluded = {item["agent_id"]: item["excluded_reason"] for item in body["not_recommended"]}
    assert set(excluded) == set(ADVISORS) - {"card-a", "card-b"}
    assert all(excluded.values())


async def test_스레드를_열고_질의하고_다시_열_수_있다(hub):
    opened = await hub.client.post(
        f"/sessions/{hub.session_id}/consult",
        json={"capability_id": CARD, "agent_ids": ["card-a", "card-b"]},
    )
    assert opened.status_code == 201
    thread_id = opened.json()["thread"]["id"]
    hub.brain.queued_plans.append(_plan("card-a", "card-b", annual_fee_max_krw=30000))

    asked = await hub.client.post(
        f"/sessions/{hub.session_id}/consult/{thread_id}/turn", json={"message": TRAVEL}
    )
    assert asked.status_code == 201
    turn = asked.json()["turn"]
    assert turn["seq"] == 1
    assert {item["agent_id"] for item in turn["responses"]} == {"card-a", "card-b"}
    assert turn["plan"]["selected"] and turn["comparison"]

    restored = (await hub.client.get(f"/sessions/{hub.session_id}/consult")).json()
    assert restored["thread"]["id"] == thread_id
    assert [item["seq"] for item in restored["turns"]] == [1]


async def test_등록되지_않은_기관을_담으면_사유와_함께_거부한다(hub):
    response = await hub.client.post(
        f"/sessions/{hub.session_id}/consult",
        json={"capability_id": CARD, "agent_ids": ["card-c"]},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "agent_not_available"


async def test_스레드가_없으면_404_로_알린다(hub):
    response = await hub.client.get(f"/sessions/{hub.session_id}/consult")

    assert response.status_code == 404
    assert response.json()["code"] == "thread_not_found"


async def test_상담_세션은_마이데이터를_받지_않고도_성립한다(hub):
    """상담은 사용자가 스스로 말한 목적만으로 된다 — 계좌·거래를 허브가 쥘 이유가 없다."""
    started = (await hub.client.post("/sessions", json={"with_profile": False})).json()
    session_id = started["session_id"]
    assert started["profile"] is None
    received = next(
        item
        for item in audit.list_events(session_id=session_id)
        if item.type == audit.SESSION_STARTED
    )
    assert received.detail["received_fields"] is None

    opened = await hub.client.post(
        f"/sessions/{session_id}/consult",
        json={"capability_id": CARD, "agent_ids": ["card-a"]},
    )
    assert opened.status_code == 201
    hub.brain.queued_plans.append(_plan("card-a", annual_fee_max_krw=30000))
    asked = await hub.client.post(
        f"/sessions/{session_id}/consult/{opened.json()['thread']['id']}/turn",
        json={"message": TRAVEL},
    )
    assert asked.status_code == 201
    assert asked.json()["turn"]["responses"][0]["status"] == "ok"


async def test_상담_요청도_기관_콘솔의_요청함에_들어온다(hub):
    """상담도 그 기관에 들어간 요청이다 — 무엇을 받았고 무엇을 돌려줬는지 콘솔이 본다."""
    thread = consult.open_thread(session_id=hub.session_id, capability_id=CARD, agent_ids=["card-a"])
    hub.brain.queued_plans.append(_plan("card-a", annual_fee_max_krw=30000))

    await _ask(hub, TRAVEL, thread_id=thread.id)

    items = (
        await hub.client.get(f"/sessions/{hub.session_id}/requests/card-a")
    ).json()["items"]
    assert len(items) == 1
    assert items[0]["result_type"] == "advice"
    assert items[0]["receipt_number"] is None
    assert "goal" in items[0]["fields"]
