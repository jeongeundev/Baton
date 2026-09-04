"""은행B — 입금(사기이용계좌) 은행 에이전트 (LLM 기반, ADR-008).

입금은행에 지급정지를 요청하는 주체는 피해자가 아니라 송금은행이다(법 제3조제4항).
요청은 별지 제2호서식 + 피해자 신청서류 사본으로 이루어진다. 근거는 docs/PROCESS.md B 영역.
"""

import json
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path

from a2a.types import AgentSkill
from fastapi import FastAPI

from server.agents.common import llm
from server.agents.common.app import create_agent_app
from server.agents.common.card import build_agent_card
from server.agents.common.executor import BatonAgentExecutor
from server.agents.common.policy import policy_extension

MOUNT_PATH = "/agents/bank-b"
NAME = "은행B (입금·사기이용계좌 은행)"
DESCRIPTION = "송금은행의 요청을 받아 사기이용계좌를 지급정지하고 통지·개시공고 요청을 수행한다"
RECEIPT_PREFIX = "BANKB"

_DATA = json.loads(
    (Path(__file__).parent / "data" / "suspect_accounts.json").read_text(encoding="utf-8")
)
# 계좌이동으로 넘겨받은 자동이체는 이 은행이 **실제로 갖게 되는** 상태다 — 등록을 접수만 하고
# 아무것도 만들지 않으면 "옮겨졌다"는 말의 근거가 없다. 원본은 두고 사본을 고친다.
_TRANSFER_ORIGIN = json.loads(
    (Path(__file__).parent / "data" / "transfer_customers.json").read_text(encoding="utf-8")
)
_TRANSFER = deepcopy(_TRANSFER_ORIGIN)


def reset_demo_state() -> None:
    """데모 세션이 시작될 때 이 은행이 넘겨받은 자동이체를 지운다 (은행A 와 같은 이유)."""
    global _TRANSFER
    _TRANSFER = deepcopy(_TRANSFER_ORIGIN)

# 요청이 성립하기 위한 최소 항목 — requester_institution 이 없으면 요청 주체가 금융회사가 아니다
REQUIRED_REQUEST_FIELDS = ("requester_institution", "target_account", "request_reason")
# 별지 제2호서식의 나머지 필수 구획 — 긴급 시 선요청 후 3영업일 내 제출 (시행령 제4조제2항)
FORM_FIELDS = ("victim", "officer", "deposit")
# 계좌이동 등록 요청의 최소 항목 — 요청 주체(해지 은행)와 그 접수번호가 없으면 근거 없는 등록이 된다
REQUIRED_TRANSFER_IN_FIELDS = (
    "requester_institution",
    "requester_receipt_number",
    "applicant_name",
    "applicant_birth_date",
    "applicant_contact",
    "autopay_summary",
)

SKILLS = [
    AgentSkill(
        id="suspend_fraud_account",
        name="사기계좌 지급정지 접수",
        description="송금은행의 지급정지 요청을 접수해 사기이용계좌 전부를 지급정지한다 (법 제4조제1항)",
        tags=["fraud", "suspension"],
    ),
    AgentSkill(
        id="transfer_in_autopay",
        name="자동이체 출금계좌 등록",
        description="해지 은행의 요청을 받아 신청인의 이 은행 계좌에 자동이체 출금을 등록한다",
        tags=["transfer", "autopay"],
    ),
]

POLICY = policy_extension(
    skills={
        "suspend_fraud_account": {
            "requires": [
                "requester_institution",
                "requester_receipt_number",
                "target_account.bank",
                "target_account.account_number",
                "request_reason",
                "victim.name",
                "victim.birth_date",
                "victim.contact",
                "officer.name",
                "officer.position",
                "officer.contact",
                "deposit.occurred_at",
                "deposit.amount_krw",
            ],
            "optional": [],
            "purpose": "송금은행의 지급정지 요청 접수 (법 제3조제4항·제4조제1항, 별지 제2호서식)",
        },
        "transfer_in_autopay": {
            "requires": [
                "requester_institution",
                "requester_receipt_number",
                "applicant_name",
                "applicant_birth_date",
                "applicant_contact",
                "autopay_summary.count",
                "autopay_summary.monthly_total_krw",
            ],
            "optional": [],
            "purpose": "해지 은행의 접수를 근거로 한 자동이체 출금계좌 등록 — 등록할 계좌는 이 은행이 자기 고객에서 찾는다",
        },
    },
    shares={
        "receipt_number": {
            "to": ["*"],
            "reason": "지급정지 접수 사실은 요청 주체와 피해자에게 제시할 수 있다",
        }
    },
)

GROUNDS_SCHEMA = {
    "type": "object",
    "properties": {"rationale": {"type": "string"}},
    "required": ["rationale"],
    "additionalProperties": False,
}

GROUNDS_SYSTEM = (
    "너는 입금은행의 지급정지 심사 담당자다. 주어진 계좌의 사정과 송금은행의 요청사유만 근거로 "
    "'사기이용계좌로 의심할 만한 사정'을 한 문단으로 서술한다. 조치 여부는 네가 정하지 않는다."
)


def _mask_number(number: str) -> str:
    return number[:3] + "*" * max(len(number) - 7, 0) + number[-4:]


def _mask_name(name: str) -> str:
    return name[0] + "*" * (len(name) - 2) + name[-1] if len(name) > 2 else name[0] + "*"


class BankBExecutor(BatonAgentExecutor):
    skill_ids = frozenset({skill.id for skill in SKILLS})

    def __init__(self) -> None:
        self._seq_date: date | None = None
        self._seq = 0

    def _issue_receipt_number(self) -> str:
        """접수번호는 코드가 만든다 — 감사·환류의 대조 키이므로 LLM 이 만들면 안 된다."""
        today = date.today()
        if today != self._seq_date:
            self._seq_date, self._seq = today, 0
        self._seq += 1
        return f"{RECEIPT_PREFIX}-{today:%Y%m%d}-{self._seq:04d}"

    async def handle(self, skill_id: str, payload: dict, prior: dict | None = None) -> dict:
        if skill_id == "transfer_in_autopay":
            return self._transfer_in_autopay(payload)
        return await self._suspend_fraud_account(payload)

    async def _suspend_fraud_account(self, payload: dict) -> dict:
        missing = [field for field in REQUIRED_REQUEST_FIELDS if not payload.get(field)]
        if missing:
            return {
                "accepted": False,
                "missing_fields": missing,
                "rejected_reason": (
                    "지급정지 요청은 송금은행(금융회사)이 별지 제2호서식으로 하는 것이다 "
                    "(법 제3조제4항) — 요청 주체와 요청사유가 확인되어야 접수한다"
                ),
            }

        number = payload["target_account"].get("account_number")
        account = next(
            (item for item in _DATA["accounts"] if item["account_number"] == number), None
        )
        received_at = datetime.now().astimezone().isoformat(timespec="seconds")

        if account is None:
            return {
                "accepted": True,
                "receipt_number": self._issue_receipt_number(),
                "received_at": received_at,
                "account_found": False,
                "suspension": {
                    "applied": False,
                    "reason": "이 은행이 관리하는 계좌가 아니다",
                    "legal_basis": "법 제4조제1항제1호",
                },
            }

        grounds = await llm.ask_structured(
            system=GROUNDS_SYSTEM,
            user=json.dumps(
                {
                    "fraud_indicators": account["fraud_indicators"],
                    "recent_deposits": account["recent_deposits"],
                    "request_reason": payload["request_reason"],
                },
                ensure_ascii=False,
            ),
            schema=GROUNDS_SCHEMA,
        )

        return {
            "accepted": True,
            "receipt_number": self._issue_receipt_number(),
            "received_at": received_at,
            "institution": _DATA["institution"],
            "requester": {
                "institution": payload["requester_institution"],
                "receipt_number": payload.get("requester_receipt_number"),
            },
            "account_found": True,
            "account": {
                "masked_number": _mask_number(account["account_number"]),
                "holder_masked": _mask_name(account["holder"]),
                "product": account["product"],
                "branch": account["branch"],
            },
            "grounds": {
                # 사정은 보유 데이터에서 온다 — LLM 은 서술만 한다
                "recognized": bool(account["fraud_indicators"]),
                "indicators": account["fraud_indicators"],
                "rationale": grounds["rationale"],
                "legal_basis": "법 제4조제1항제1호",
            },
            "suspension": {
                "applied": True,
                "timing": "즉시",
                "suspended_at": received_at,
                "scope": "사기이용계좌 전부",
                "legal_deadline_days": None,  # 법령은 "즉시"만 규정 (PROCESS.md 미확인 #18)
                "ledger_recorded": True,
                "legal_basis": "법 제4조제1항",
            },
            "notifications": {
                "timing": "지체 없이",
                "legal_basis": "법 제4조제2항",
                "targets": _DATA["notification_targets"],
                "public_notice_when_unreachable": {
                    "min_days": 14,
                    "unit": "calendar_days",
                    "legal_basis": "시행령 제5조제2항",
                },
            },
            "pending_form_fields": [field for field in FORM_FIELDS if not payload.get(field)],
            "document_submission": {
                "days": 3,
                "unit": "business_days",
                "basis": "지급정지를 요청한 날",
                "basis_date": received_at[:10],
                "form": "별지 제2호서식 지급정지요청서(금융회사용)",
                "attachment": "피해자의 피해구제 신청서류 사본 1부",
                "legal_basis": "시행령 제4조제2항제1호 가목",
            },
            "claim_extinction_request": {
                "requested": True,
                "to": "금융감독원",
                "timing": "지체 없이",
                "legal_basis": "법 제5조제1항",
            },
        }

    def _transfer_in_autopay(self, payload: dict) -> dict:
        """계좌이동 등록 접수. 정해진 항목을 대조하는 일이라 LLM 판단이 끼어들 자리가 없다."""
        missing = [field for field in REQUIRED_TRANSFER_IN_FIELDS if not payload.get(field)]
        if missing:
            return {
                "accepted": False,
                "missing_fields": missing,
                "rejected_reason": (
                    "자동이체 출금계좌 등록은 해지 은행의 접수를 근거로 하는 것이다 — "
                    "요청 주체와 그 접수번호, 신청인 확인 항목이 있어야 접수한다"
                ),
            }

        customer = next(
            (
                item
                for item in _TRANSFER["customers"]
                if item["name"] == payload["applicant_name"]
                and item["birth_date"] == payload["applicant_birth_date"]
            ),
            None,
        )
        # 등록할 계좌는 허브가 지정하지 않는다 — 신규 은행이 자기 고객 계좌를 찾는 것이 실제 절차다
        if customer is None:
            return {
                "accepted": False,
                "account_found": False,
                "rejected_reason": "신청인 명의의 계좌를 이 은행에서 찾지 못했다",
            }

        summary = payload["autopay_summary"]
        registration = _TRANSFER["registration"]
        received_at = datetime.now().astimezone().isoformat(timespec="seconds")
        # 접수와 동시에 등록한다. 개별 자동이체 내역은 넘어오지 않으므로(ADR-004) 이 은행이
        # 갖는 것은 요청 주체·접수번호와 건수·합계다 — 실제 계좌이동에서도 그 이상은 오지 않는다
        customer.setdefault("inbound_autopay", []).append(
            {
                "from_institution": payload["requester_institution"],
                "from_receipt_number": payload["requester_receipt_number"],
                "count": summary["count"],
                "monthly_total_krw": summary["monthly_total_krw"],
                "registered_at": received_at,
            }
        )
        return {
            "accepted": True,
            "receipt_number": self._issue_receipt_number(),
            "received_at": received_at,
            "institution": _TRANSFER["institution"],
            "requester": {
                "institution": payload["requester_institution"],
                "receipt_number": payload["requester_receipt_number"],
            },
            "account_found": True,
            "account": {
                "masked_number": _mask_number(customer["account_number"]),
                "holder_masked": _mask_name(customer["name"]),
                "product": customer["product"],
                "branch": customer["branch"],
            },
            "registered_count": summary["count"],
            "monthly_total_krw": summary["monthly_total_krw"],
            # 이 계좌가 지금 보유한 자동이체 총 건수 — 등록이 실제로 남았음을 대조할 수 있다
            "autopay_total": len(customer["inbound_autopay"]),
            "effective_from": (
                date.today() + timedelta(days=registration["lead_days"])
            ).isoformat(),
            "scope": registration["scope"],
            "note": registration["note"],
        }


EXECUTOR_CLASS = BankBExecutor


def create_app(*, base_url: str) -> FastAPI:
    card = build_agent_card(
        name=NAME,
        description=DESCRIPTION,
        base_url=base_url,
        mount_path=MOUNT_PATH,
        skills=SKILLS,
        extensions=[POLICY],
    )
    return create_agent_app(card=card, executor=BankBExecutor())
