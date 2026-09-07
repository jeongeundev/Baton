"""D저축은행 예적금 상담 AI — 상품 상담 (LLM 기반, ADR-003).

같은 금융회사도 영역마다 다른 AI 를 운영한다. 이 AI 는 DEPOSIT 영역만 담당하고, 다른
영역의 질문은 이 회사의 다른 AI 몫이다 — 그 선별은 허브의 capability 매칭이 한다.
공통 규칙은 server/agents/common/advisor.py 에 있다.
"""

import json
from pathlib import Path

from a2a.types import AgentCard
from fastapi import FastAPI

from server.agents.common import advisor

MOUNT_PATH = "/agents/savings-d-deposit"
NAME = "D저축은행 예적금 상담 AI"
DOMAIN = advisor.DEPOSIT
# 이 회사는 예금·적금 두 가지만 취급해 상품 종류를 따로 받지 않는다 —
# 그 조건은 최소화 단계에서 차단된다
REQUIRES = tuple(f for f in DOMAIN.requires if f != "constraints.product_type")

CATALOG = json.loads(
    (Path(__file__).parent / "data" / "products.json").read_text(encoding="utf-8")
)
INSTITUTION = CATALOG["institution"]
DESCRIPTION = (
    f"{INSTITUTION} 가 취급하는 {DOMAIN.label} 상품 중 고객의 목적과 조건에 맞는 상품을"
    " 근거와 함께 안내한다"
)

SKILLS = [advisor.recommend_skill(domain=DOMAIN, institution=INSTITUTION)]


class Executor(advisor.ProductAdvisorExecutor):
    skill_ids = frozenset({DOMAIN.capability_id})
    domain = DOMAIN
    catalog = CATALOG


EXECUTOR_CLASS = Executor


def build_card(*, base_url: str) -> AgentCard:
    return advisor.build_card(
        name=NAME,
        description=DESCRIPTION,
        base_url=base_url,
        mount_path=MOUNT_PATH,
        domain=DOMAIN,
        institution=INSTITUTION,
        requires=REQUIRES,
    )


def create_app(*, base_url: str) -> FastAPI:
    return advisor.create_app(card=build_card(base_url=base_url), executor=Executor())
