"""금융사 상담 AI 공통 — 자기 상품 카탈로그에만 근거해 답한다 (ADR-003).

실행 권한이 없는 상담형 서비스가 공유하는 부분이다. 회사마다 다른 것은 상품 데이터와 받는
필드뿐이고, "무엇을 근거로 답하는가"의 규칙은 여기 한 곳에 있다.

이 파일의 핵심은 grounding 이다. LLM 이 돌려준 추천은 product_id 로만 받아들이고, 상품의
사실 정보는 전부 카탈로그에서 다시 읽는다. 모델이 지어낸 상품은 대조에서 탈락하고, 모델이
지어낸 값은 애초에 응답에 실리지 않는다 — 상담 결과가 판매 가능한 상품과 어긋나는 것은
금융 도메인에서 그 자체로 사고다.

상품의 상세 필드는 도메인마다 다르다(카드의 연회비, 대출의 금리, 예금의 만기). 그래서 표시
계약만 공통으로 둔다: 모든 상품은 `headline` 한 줄과 `benefits` 목록을 갖고, 화면은 그
둘만 읽는다. 도메인별 상세는 카탈로그가 자유롭게 갖고 상담 AI 의 판단 근거로만 쓰인다.

데이터 경계도 여기서 성립한다. 프롬프트에 들어가는 카탈로그는 이 에이전트가 보유한 것뿐이고,
검토한 상품 id 를 응답에 담아 "이 AI 가 본 범위"를 요청자가 확인할 수 있게 한다.
"""

import json
from dataclasses import dataclass

from a2a.types import AgentCard, AgentExtension, AgentSkill
from fastapi import FastAPI

from server.agents.common import llm
from server.agents.common.app import create_agent_app
from server.agents.common.card import build_agent_card
from server.agents.common.executor import BatonAgentExecutor
from server.agents.common.policy import policy_extension


@dataclass(frozen=True)
class Domain:
    """상담 영역 하나. capability 어휘(server/orchestrator/capabilities.py)와 짝을 이룬다."""

    capability_id: str
    label: str  # "카드" — 스킬 이름과 프롬프트에 쓴다
    requires: tuple[str, ...]


CARD = Domain(
    capability_id="recommend_card_products",
    label="카드",
    requires=(
        "goal",
        "constraints.annual_fee_max_krw",
        "constraints.benefit_focus",
        "constraints.card_type",
    ),
)
LOAN = Domain(
    capability_id="recommend_loan_products",
    label="대출",
    requires=(
        "goal",
        "constraints.amount_krw",
        "constraints.loan_purpose",
        "constraints.repayment_years",
    ),
)
DEPOSIT = Domain(
    capability_id="recommend_deposit_products",
    label="예·적금",
    requires=(
        "goal",
        "constraints.amount_krw",
        "constraints.term_months",
        "constraints.product_type",
    ),
)

SYSTEM = """너는 {institution} 의 {label} 상담 담당자다.
아래 catalog 에 있는 {institution} 상품만 보고 답한다. 다른 회사 상품은 알지 못하며 언급하지 않는다.
catalog 에 없는 상품을 만들어내지 마라. 추천은 반드시 catalog 의 product_id 로만 지목한다.
고객의 목적과 조건에 맞는 상품이 없으면 matched 를 false 로 두고 왜 없는지 no_match_reason 에 적는다.
조건에 가깝지만 완전히 맞지는 않는 상품이 있으면 추천하되 match_reason 에 어긋나는 점을 밝힌다.
접수·신청·발급 같은 실행은 네 권한이 아니다. 안내만 한다.

match_reason 은 한두 문장, advice 는 세 문장을 넘기지 않는다. 표나 마크다운 문법은 쓰지 마라.
"""

SCHEMA = {
    "type": "object",
    "properties": {
        "matched": {"type": "boolean"},
        "recommendations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "product_id": {"type": "string"},
                    "match_reason": {"type": "string"},
                    "highlights": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["product_id", "match_reason", "highlights"],
                "additionalProperties": False,
            },
        },
        "advice": {"type": "string"},
        "no_match_reason": {"type": ["string", "null"]},
    },
    "required": ["matched", "recommendations", "advice", "no_match_reason"],
    "additionalProperties": False,
}

NO_GROUNDED_MATCH = "조건에 맞는 상품을 이 회사 상품에서 찾지 못했다"


def recommend_skill(*, domain: Domain, institution: str) -> AgentSkill:
    return AgentSkill(
        id=domain.capability_id,
        name=f"{domain.label} 상품 상담·추천",
        description=(
            f"{institution} 가 취급하는 {domain.label} 상품 중 고객의 목적·조건에 맞는 상품을"
            " 근거와 함께 안내한다 (상담 전용 — 신청·실행은 하지 않는다)"
        ),
        tags=["consult", domain.label, "recommendation"],
    )


def recommend_policy(
    *, domain: Domain, institution: str, requires: tuple[str, ...] | None = None
) -> AgentExtension:
    """이 회사가 상담을 위해 받는 필드를 선언한다 — 그 밖의 필드는 최소화 단계에서 차단된다.

    requires 를 주면 도메인 기본값 대신 그 목록을 선언한다. 같은 도메인이라도 회사마다
    취급 범위가 달라 받지 않는 조건이 있다.
    """
    return policy_extension(
        skills={
            domain.capability_id: {
                "requires": list(requires if requires is not None else domain.requires),
                "optional": [],
                "purpose": f"{institution} 의 {domain.label} 상품 중 고객 목적에 맞는 상품을 찾기 위한 조건",
            }
        },
    )


def build_card(
    *,
    name: str,
    description: str,
    base_url: str,
    mount_path: str,
    domain: Domain,
    institution: str,
    requires: tuple[str, ...] | None = None,
) -> AgentCard:
    return build_agent_card(
        name=name,
        description=description,
        base_url=base_url,
        mount_path=mount_path,
        skills=[recommend_skill(domain=domain, institution=institution)],
        extensions=[
            recommend_policy(domain=domain, institution=institution, requires=requires)
        ],
    )


class ProductAdvisorExecutor(BatonAgentExecutor):
    """상품 카탈로그 하나를 근거로 상담하는 executor. 하위 클래스는 domain 과 catalog 만 준다."""

    domain: Domain = CARD
    catalog: dict = {}

    @property
    def _products(self) -> list[dict]:
        return self.catalog["products"]

    def _base(self) -> dict:
        """이 AI 가 검토한 범위 — 응답마다 같이 나가야 경계가 화면에서 확인된다."""
        return {
            "institution": self.catalog["institution"],
            "domain": self.domain.label,
            "catalog_size": len(self._products),
            "reviewed_product_ids": [item["product_id"] for item in self._products],
        }

    async def handle(self, skill_id: str, payload: dict, prior: dict | None = None) -> dict:
        goal = payload.get("goal")
        if not isinstance(goal, str) or not goal.strip():
            return {
                **self._base(),
                "matched": False,
                "recommendations": [],
                "advice": "",
                "missing_fields": ["goal"],
                "no_match_reason": "상담할 목적이 전달되지 않았다",
            }

        constraints = payload.get("constraints")
        constraints = constraints if isinstance(constraints, dict) else {}
        verdict = await llm.ask_structured(
            system=SYSTEM.format(
                institution=self.catalog["institution"], label=self.domain.label
            ),
            user=json.dumps(
                {"goal": goal, "constraints": constraints, "catalog": self._products},
                ensure_ascii=False,
            ),
            schema=SCHEMA,
        )

        recommendations = self._grounded(verdict["recommendations"])
        matched = bool(recommendations)
        return {
            **self._base(),
            "matched": matched,
            "recommendations": recommendations,
            "advice": verdict["advice"],
            "no_match_reason": None if matched else (verdict["no_match_reason"] or NO_GROUNDED_MATCH),
        }

    def _grounded(self, recommended: list[dict]) -> list[dict]:
        """카탈로그에 있는 상품만 남긴다. 사실 정보는 전부 카탈로그의 것이고, 상담 AI 가
        덧붙이는 것은 판단의 근거뿐이다."""
        by_id = {item["product_id"]: item for item in self._products}
        grounded: list[dict] = []
        seen: set[str] = set()
        for item in recommended:
            product = by_id.get(item["product_id"])
            if product is None or product["product_id"] in seen:
                continue
            seen.add(product["product_id"])
            grounded.append(
                {
                    **product,
                    "match_reason": item["match_reason"],
                    "highlights": item["highlights"],
                }
            )
        return grounded


def create_app(*, card: AgentCard, executor: ProductAdvisorExecutor) -> FastAPI:
    return create_agent_app(card=card, executor=executor)
