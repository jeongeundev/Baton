"""금융사 상담 AI(카드 추천) 테스트.

이 파일이 증명하는 것은 두 가지다.
① grounding — 상담 AI 는 자기 카탈로그에 있는 상품만 답한다. LLM 이 지어낸 상품·값은 버린다.
② 데이터 경계 — 한 카드사 AI 가 검토하는 상품은 자기 회사 것뿐이고, 그 사실이 응답에 남는다.

LLM 호출은 전부 mock 한다.
"""

import json

import pytest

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
from server.orchestrator.policy import parse_card_policy

CARD = advisor.CARD.capability_id
BASE_URL = "http://localhost:8000"

# 등록될 수 있는 상담 AI 전부. 새 AI 를 붙이면 여기에 더한다.
ADVISORS = (
    card_a,
    card_b,
    card_c,
    card_a_loan,
    bank_a_loan,
    savings_d_loan,
    bank_c_deposit,
    bank_a_deposit,
    savings_d_deposit,
)

TRAVEL_GOAL = {
    "goal": "해외여행에 좋은 신용카드를 찾고 싶다",
    "constraints": {"annual_fee_max_krw": 30000, "benefit_focus": "해외 결제 적립"},
}


def _fake_llm(monkeypatch, reply: dict) -> list[dict]:
    """LLM 을 고정 응답으로 바꾸고, 실제로 넘어간 user 프롬프트를 모아 돌려준다."""
    seen: list[dict] = []

    async def fake_ask_structured(*, system: str, user: str, schema: dict) -> dict:
        seen.append({"system": system, "user": json.loads(user)})
        return reply

    monkeypatch.setattr(llm, "ask_structured", fake_ask_structured)
    return seen


def _reply(*product_ids: str, matched: bool = True, no_match_reason: str | None = None) -> dict:
    return {
        "matched": matched,
        "recommendations": [
            {
                "product_id": product_id,
                "match_reason": f"{product_id} 는 조건에 맞는다",
                "highlights": ["해외 적립"],
                # 상담 AI 가 지어낸 값 — 코드는 카탈로그의 값을 써야 한다
                "name": "LLM 이 지어낸 이름",
                "annual_fee_krw": 999999,
            }
            for product_id in product_ids
        ],
        "advice": "조건에 맞는 카드를 추렸다",
        "no_match_reason": no_match_reason,
    }


# ── grounding ──────────────────────────────────────────────────────────────


async def test_카탈로그에_없는_상품은_버린다(monkeypatch):
    _fake_llm(monkeypatch, _reply("A-TRV-01", "A-지어낸-상품", "B-TRV-02"))

    data = await card_a.EXECUTOR_CLASS().handle(CARD, TRAVEL_GOAL)

    assert [item["product_id"] for item in data["recommendations"]] == ["A-TRV-01"]


async def test_추천_상품의_사실정보는_카탈로그에서_온다(monkeypatch):
    _fake_llm(monkeypatch, _reply("A-TRV-01"))

    data = await card_a.EXECUTOR_CLASS().handle(CARD, TRAVEL_GOAL)
    recommended = data["recommendations"][0]

    assert recommended["name"] == "글로벌 트래블"
    assert recommended["annual_fee_krw"] == 30000
    # 근거 문장만 상담 AI 가 쓴다
    assert recommended["match_reason"] == "A-TRV-01 는 조건에 맞는다"


async def test_추천이_모두_버려지면_matched_는_거짓이_된다(monkeypatch):
    _fake_llm(monkeypatch, _reply("없는-상품-01"))

    data = await card_a.EXECUTOR_CLASS().handle(CARD, TRAVEL_GOAL)

    assert data["matched"] is False
    assert data["recommendations"] == []
    assert data["no_match_reason"]


async def test_상담_AI_가_찾지_못하면_사유를_돌려준다(monkeypatch):
    _fake_llm(monkeypatch, _reply(matched=False, no_match_reason="대한항공 마일리지 상품이 없다"))

    data = await card_b.EXECUTOR_CLASS().handle(
        CARD,
        {"goal": "대한항공 마일리지 카드", "constraints": {}},
    )

    assert data["matched"] is False
    assert data["no_match_reason"] == "대한항공 마일리지 상품이 없다"


async def test_목적이_없으면_처리하지_않는다(monkeypatch):
    _fake_llm(monkeypatch, _reply("A-TRV-01"))

    data = await card_a.EXECUTOR_CLASS().handle(CARD, {"goal": "  "})

    assert data["matched"] is False
    assert data["missing_fields"] == ["goal"]


# ── 데이터 경계 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "module,institution,prefix",
    [(card_a, "A카드", "A-"), (card_b, "B카드", "B-"), (card_c, "C은행", "C-")],
)
async def test_상담_AI_는_자기_회사_상품만_검토한다(monkeypatch, module, institution, prefix):
    seen = _fake_llm(monkeypatch, _reply())

    data = await module.EXECUTOR_CLASS().handle(CARD, TRAVEL_GOAL)

    assert data["institution"] == institution
    assert data["catalog_size"] == len(data["reviewed_product_ids"])
    assert all(item.startswith(prefix) for item in data["reviewed_product_ids"])
    # 다른 회사 상품은 프롬프트에도 들어가지 않는다 — 격리는 프롬프트 이전에 성립한다
    prompted = [item["product_id"] for item in seen[0]["user"]["catalog"]]
    assert all(item.startswith(prefix) for item in prompted)


async def test_회사마다_검토_대상이_다르다(monkeypatch):
    _fake_llm(monkeypatch, _reply())

    reviewed = [
        set(
            (await module.EXECUTOR_CLASS().handle(CARD, TRAVEL_GOAL))[
                "reviewed_product_ids"
            ]
        )
        for module in (card_a, card_b, card_c)
    ]

    assert reviewed[0] & reviewed[1] == set()
    assert reviewed[1] & reviewed[2] == set()
    assert reviewed[0] & reviewed[2] == set()


# ── 입력이 결과를 바꾼다 ───────────────────────────────────────────────────


async def test_조건이_바뀌면_상담_AI_에_넘어가는_요청도_바뀐다(monkeypatch):
    seen = _fake_llm(monkeypatch, _reply("A-TRV-01"))
    executor = card_a.EXECUTOR_CLASS()

    await executor.handle(CARD, TRAVEL_GOAL)
    await executor.handle(
        CARD,
        {"goal": "대한항공 마일리지 카드", "constraints": {"benefit_focus": "마일리지"}},
    )

    assert seen[0]["user"]["goal"] != seen[1]["user"]["goal"]
    assert seen[0]["user"]["constraints"] != seen[1]["user"]["constraints"]


# ── 카드·정책 선언 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "module,capability",
    [
        (card_a, CARD),
        (card_b, CARD),
        (card_c, CARD),
        (card_a_loan, advisor.LOAN.capability_id),
        (bank_a_loan, advisor.LOAN.capability_id),
        (savings_d_loan, advisor.LOAN.capability_id),
        (bank_c_deposit, advisor.DEPOSIT.capability_id),
        (bank_a_deposit, advisor.DEPOSIT.capability_id),
        (savings_d_deposit, advisor.DEPOSIT.capability_id),
    ],
)
def test_상담_AI_는_자기_영역_스킬_하나만_광고한다(module, capability):
    """상담 AI 하나가 한 영역을 담당한다 — 이 선언이 곧 허브의 선별 근거다."""
    assert [skill.id for skill in module.SKILLS] == [capability]
    assert module.create_app(base_url=BASE_URL) is not None


def _requires(module) -> frozenset[str]:
    card = module.build_card(base_url=BASE_URL)
    return parse_card_policy(card).requires(module.DOMAIN.capability_id)


def test_카드사마다_받는_필드가_다르다():
    # C은행은 신용카드만 발급하므로 카드 종류를 받지 않는다 — 그 필드는 최소화 단계에서 차단된다
    assert "constraints.card_type" in _requires(card_a)
    assert "constraints.card_type" in _requires(card_b)
    assert "constraints.card_type" not in _requires(card_c)


def test_영역마다_오가는_조건_어휘가_다르다():
    """카드의 연회비 조건이 대출 상담에 나갈 수는 없다 — 어휘가 capability 마다 갈린다."""
    assert "constraints.annual_fee_max_krw" in _requires(card_a)
    assert "constraints.repayment_years" in _requires(card_a_loan)
    assert "constraints.term_months" in _requires(bank_c_deposit)
    assert _requires(card_a) & _requires(card_a_loan) == frozenset({"goal"})


def test_한_영역을_여러_회사가_나눠_맡는다():
    """비교가 성립하려면 한 영역에 회사가 둘 이상 있어야 한다 — 답이 하나면 비교할 것이 없다."""
    by_domain: dict[str, set[str]] = {}
    for module in ADVISORS:
        by_domain.setdefault(module.DOMAIN.capability_id, set()).add(module.INSTITUTION)

    assert by_domain[CARD] == {"A카드", "B카드", "C은행"}
    assert by_domain[advisor.LOAN.capability_id] == {"A카드", "은행A", "D저축은행"}
    assert by_domain[advisor.DEPOSIT.capability_id] == {"C은행", "은행A", "D저축은행"}


def test_같은_영역이라도_회사마다_받는_조건이_다르다():
    """D저축은행은 용도·상품 종류를 묻지 않는다 — 그 필드는 최소화 단계에서 차단된다."""
    assert "constraints.loan_purpose" in _requires(bank_a_loan)
    assert "constraints.loan_purpose" not in _requires(savings_d_loan)
    assert "constraints.product_type" in _requires(bank_a_deposit)
    assert "constraints.product_type" not in _requires(savings_d_deposit)


def test_회사마다_취급하는_상품_종류가_다르다():
    """같은 영역이라도 취급 범위가 갈려야 어느 한 곳이 "없다"고 답한다."""
    def types(module) -> set[str]:
        return {item["product_type"] for item in module.CATALOG["products"]}

    # 담보·전세 대출은 은행A 만 취급하고, 카드론은 A카드 만 취급한다
    assert "주택담보대출" in types(bank_a_loan)
    assert "주택담보대출" not in types(card_a_loan) | types(savings_d_loan)
    assert "카드론" not in types(bank_a_loan) | types(savings_d_loan)
    # 외화예금은 은행A 만, 청년 적금은 C은행 만 취급한다
    assert "외화예금" in types(bank_a_deposit)
    assert "외화예금" not in types(bank_c_deposit) | types(savings_d_deposit)


def test_같은_기관도_영역마다_다른_AI_를_운영한다():
    assert card_a.INSTITUTION == card_a_loan.INSTITUTION
    assert card_a.DOMAIN.capability_id != card_a_loan.DOMAIN.capability_id
    assert card_c.INSTITUTION == bank_c_deposit.INSTITUTION
    assert card_c.DOMAIN.capability_id != bank_c_deposit.DOMAIN.capability_id
    assert bank_a_loan.INSTITUTION == bank_a_deposit.INSTITUTION
    assert bank_a_loan.DOMAIN.capability_id != bank_a_deposit.DOMAIN.capability_id


@pytest.mark.parametrize(
    "module,prefix",
    [
        (card_a_loan, "AL-"),
        (bank_a_loan, "BAL-"),
        (savings_d_loan, "SDL-"),
        (bank_c_deposit, "CD-"),
        (bank_a_deposit, "BAD-"),
        (savings_d_deposit, "SDD-"),
    ],
)
async def test_다른_영역_AI_도_자기_카탈로그만_본다(monkeypatch, module, prefix):
    seen = _fake_llm(monkeypatch, _reply())

    data = await module.EXECUTOR_CLASS().handle(
        module.DOMAIN.capability_id, {"goal": "목돈을 굴리고 싶다", "constraints": {}}
    )

    assert all(item.startswith(prefix) for item in data["reviewed_product_ids"])
    assert all(
        item["product_id"].startswith(prefix) for item in seen[0]["user"]["catalog"]
    )


def test_모든_상품은_화면이_읽는_표시_계약을_지킨다():
    """도메인마다 상세 필드가 달라도 화면은 headline·benefits 만 읽는다."""
    for module in ADVISORS:
        for product in module.CATALOG["products"]:
            assert product["headline"], product["product_id"]
            assert product["benefits"], product["product_id"]
