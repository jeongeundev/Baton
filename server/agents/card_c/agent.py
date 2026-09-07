"""C은행 카드 상담 AI — 상품 상담 (LLM 기반, ADR-003).

실행 권한이 없는 상담형 서비스다. 이 회사가 취급하는 상품 카탈로그 밖의 것은 알지 못하고,
신청·발급 같은 상태 변경은 하지 않는다. 공통 규칙은 server/agents/common/advisor.py 에 있다.
"""

import json
from pathlib import Path

from a2a.types import AgentCard
from fastapi import FastAPI

from server.agents.common import advisor

MOUNT_PATH = "/agents/card-c"
NAME = "C은행 카드 상담 AI"
DOMAIN = advisor.CARD
# 이 회사는 신용카드만 발급하므로 카드 종류를 받지 않는다 — 그 조건은 최소화 단계에서 차단된다
REQUIRES = tuple(f for f in advisor.CARD.requires if f != "constraints.card_type")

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
