"""금융감독원 피해구제 에이전트 (LLM 기반, ADR-008).

경계가 핵심이다: 피해구제 신청을 접수하는 주체는 금융회사이고(법 제3조제1항),
금융감독원의 법정 역할은 채권소멸절차 개시공고·채권소멸 통지·피해환급금 결정이다
(법 제5조·제9조·제10조). 그래서 이 에이전트는 접수하지 않고 초안과 시한만 제공한다.
근거는 docs/PROCESS.md C 영역.
"""

import json
from pathlib import Path

from a2a.types import AgentSkill
from fastapi import FastAPI

from server.agents.common import llm
from server.agents.common.app import create_agent_app
from server.agents.common.card import build_agent_card
from server.agents.common.executor import BatonAgentExecutor
from server.agents.common.policy import policy_extension

MOUNT_PATH = "/agents/fss-relief"
NAME = "금융감독원 피해구제"
DESCRIPTION = "피해구제 신청서 초안을 작성하고 채권소멸·환급까지의 법정 시한을 안내한다 (접수는 금융회사 소관)"

_RULES = json.loads(
    (Path(__file__).parent / "data" / "relief_rules.json").read_text(encoding="utf-8")
)

_SECTIONS = _RULES["form"]["sections"]
REQUIRED_APPLICATION_FIELDS = (*_SECTIONS, "claim_reason")

SKILLS = [
    AgentSkill(
        id="draft_relief_application",
        name="피해구제 신청 초안 작성",
        description="별지 제1호서식 「피해구제신청서」 초안을 작성한다 — 접수는 금융회사가 한다",
        tags=["relief", "draft"],
    ),
    AgentSkill(
        id="explain_deadlines",
        name="시한 안내",
        description="서면 제출·개시공고·채권소멸·환급금 결정의 법정 시한을 안내한다",
        tags=["relief", "deadline"],
    ),
]

POLICY = policy_extension(
    skills={
        "draft_relief_application": {
            "requires": [
                "victim.name",
                "victim.birth_date",
                "victim.address",
                "victim.phone",
                "victim.mobile",
                "victim.email",
                "transfer.bank",
                "transfer.branch",
                "transfer.product",
                "transfer.account_number",
                "transfer.holder",
                "transfer.occurred_at",
                "transfer.amount_krw",
                "fraud_account.bank",
                "fraud_account.account_number",
                "fraud_account.holder",
                "fraud_account.deposited_at",
                "fraud_account.amount_krw",
                "refund_account.bank",
                "refund_account.account_number",
                "refund_account.holder",
                "claim_reason",
            ],
            "optional": [],
            "purpose": "피해구제 신청서(별지 제1호서식) 초안 작성 — 접수는 금융회사 소관이다 (법 제5·9·10조)",
        }
    },
    shares={},
)

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {"claim_reason_statement": {"type": "string"}},
    "required": ["claim_reason_statement"],
    "additionalProperties": False,
}

SUMMARY_SCHEMA = {
    "type": "object",
    "properties": {"summary": {"type": "string"}},
    "required": ["summary"],
    "additionalProperties": False,
}

DRAFT_SYSTEM = (
    "너는 금융감독원의 피해구제 상담 담당자다. 피해자의 진술을 "
    "「피해구제신청서」의 '피해구제 신청사유' 란에 그대로 옮겨 적을 수 있는 문장으로 다듬는다. "
    "사실을 추가하지 마라. 접수번호·접수일자는 신청을 받는 금융회사가 적는다."
)
SUMMARY_SYSTEM = (
    "너는 금융감독원의 피해구제 상담 담당자다. 주어진 법정 시한 목록을 보고 "
    "피해자가 가장 먼저 챙겨야 할 것을 한 문장으로 말한다. 시한 값을 바꾸거나 새로 만들지 마라."
)


class FssReliefExecutor(BatonAgentExecutor):
    skill_ids = frozenset({skill.id for skill in SKILLS})

    async def handle(self, skill_id: str, payload: dict, prior: dict | None = None) -> dict:
        if skill_id == "draft_relief_application":
            return await self._draft_relief_application(payload)
        return await self._explain_deadlines()

    async def _draft_relief_application(self, payload: dict) -> dict:
        statement = await llm.ask_structured(
            system=DRAFT_SYSTEM,
            user=json.dumps({"claim_reason": payload.get("claim_reason", "")}, ensure_ascii=False),
            schema=DRAFT_SCHEMA,
        )

        # 서식에 선언된 항목만 초안에 싣는다 — 서식 밖 필드는 통과시키지 않는다
        draft = {
            section: {
                field: (payload.get(section) or {}).get(field) for field in fields
            }
            for section, fields in _SECTIONS.items()
        }
        draft["claim_reason"] = statement["claim_reason_statement"]

        return {
            "form": {"name": _RULES["form"]["name"], "legal_basis": _RULES["form"]["legal_basis"]},
            "draft": draft,
            "missing_fields": [
                field for field in REQUIRED_APPLICATION_FIELDS if not payload.get(field)
            ],
            "agency_filled_fields": _RULES["form"]["agency_filled"],
            "required_attachments": _RULES["required_attachments"],
            "submit_to": _RULES["submit_to"],
            "written_submission": _RULES["written_submission"],
            "false_claim_warning": _RULES["false_claim_warning"],
        }

    async def _explain_deadlines(self) -> dict:
        deadlines = _RULES["deadlines"]
        summary = await llm.ask_structured(
            system=SUMMARY_SYSTEM,
            user=json.dumps(deadlines, ensure_ascii=False),
            schema=SUMMARY_SCHEMA,
        )

        return {
            "summary": summary["summary"],
            "deadlines": deadlines,
            "no_numeric_deadline": _RULES["no_numeric_deadline"],
            "note": "'즉시'·'지체 없이' 로만 규정된 항목에는 법령상 숫자 시한이 없다",
            "refund_formula": _RULES["refund_formula"],
        }


EXECUTOR_CLASS = FssReliefExecutor


def create_app(*, base_url: str) -> FastAPI:
    card = build_agent_card(
        name=NAME,
        description=DESCRIPTION,
        base_url=base_url,
        mount_path=MOUNT_PATH,
        skills=SKILLS,
        extensions=[POLICY],
    )
    return create_agent_app(card=card, executor=FssReliefExecutor())
