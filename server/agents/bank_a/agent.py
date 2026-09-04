"""은행A — 주거래·송금 은행 에이전트 (LLM 기반, ADR-008).

법률상 피해자가 하는 행위는 "피해구제 신청"이고 지급정지는 그 신청을 받은 금융회사의
조치다(법 제3조제1항·제4조제1항). 절차·항목·시한의 근거는 docs/PROCESS.md A 영역.
"""

import json
from copy import deepcopy
from datetime import date, datetime, time, timedelta
from pathlib import Path

from a2a.types import AgentSkill
from fastapi import FastAPI

from server.agents.common import llm
from server.agents.common.app import create_agent_app
from server.agents.common.card import build_agent_card
from server.agents.common.executor import BatonAgentExecutor
from server.agents.common.policy import policy_extension

MOUNT_PATH = "/agents/bank-a"
NAME = "은행A (주거래·송금 은행)"
DESCRIPTION = "피해자 계좌의 이상거래를 확인하고 피해구제 신청을 접수해 지급정지를 조치한다"
RECEIPT_PREFIX = "BANKA"

_DATA = json.loads((Path(__file__).parent / "data" / "accounts.json").read_text(encoding="utf-8"))

# 자동이체는 이 은행이 **실제로 바꾸는** 상태다 — 해지를 접수만 하고 목록을 그대로 두면
# "에이전트가 일을 했다"는 주장이 성립하지 않는다. 원본은 읽기 전용으로 두고 사본을 고친다.
_AUTOPAY_ORIGIN = json.loads(
    (Path(__file__).parent / "data" / "autopay.json").read_text(encoding="utf-8")
)
_AUTOPAY = deepcopy(_AUTOPAY_ORIGIN)


def reset_demo_state() -> None:
    """데모 세션이 시작될 때 이 은행의 계좌 상태를 처음으로 되돌린다.

    실제 은행에는 없는 동작이다. 데모에서는 심사자가 여러 번·여러 명이 같은 합성 고객으로
    같은 업무를 해보므로, 앞선 실행이 남긴 해지 결과가 다음 심사자의 화면을 비우면 안 된다.
    """
    global _AUTOPAY
    _AUTOPAY = deepcopy(_AUTOPAY_ORIGIN)

# 시행령 제3조제2항 전단 — 전화·구술 신청 시 금융회사가 확인해야 하는 항목
REQUIRED_CLAIM_FIELDS = (
    "victim_name",
    "victim_birth_date",
    "victim_contact",
    "victim_address",
    "damage_detail",
    "claim_reason",
)

# 계좌이동(자동이체 출금계좌 변경) 해지 요청이 성립하기 위한 최소 항목 — 신청인 확인 + 대상 계좌 특정
REQUIRED_TRANSFER_OUT_FIELDS = (
    "applicant_name",
    "applicant_birth_date",
    "applicant_contact",
    "source_account",
)

SKILLS = [
    AgentSkill(
        id="check_suspicious_transfer",
        name="이상거래 확인",
        description="최근 이체 내역에서 피해의심거래를 확인하고 임시조치 여부를 알린다 (법 제2조의5)",
        tags=["fraud", "detection"],
    ),
    AgentSkill(
        id="file_relief_claim",
        name="피해구제 신청 접수",
        description="전화·구술 피해구제 신청을 접수하고 지급정지를 조치한다 (법 제3조제1항·제4조제1항)",
        tags=["relief", "suspension"],
    ),
    AgentSkill(
        id="transfer_out_autopay",
        name="자동이체 출금계좌 해지",
        description="계좌이동 신청을 접수해 이 은행 출금계좌에 등록된 자동이체를 해지한다",
        tags=["transfer", "autopay"],
    ),
]

POLICY = policy_extension(
    skills={
        "file_relief_claim": {
            "requires": [
                "victim_name",
                "victim_birth_date",
                "victim_contact",
                "victim_address",
                "damage_detail",
                "claim_reason",
                "damage_transfer.occurred_at",
                "damage_transfer.amount_krw",
            ],
            "optional": [],
            "purpose": "전화·구술 피해구제 신청 접수 (법 제3조제1항, 시행령 제3조제2항 전단)",
        },
        "transfer_out_autopay": {
            "requires": [
                "applicant_name",
                "applicant_birth_date",
                "applicant_contact",
                "source_account.bank",
                "source_account.account_number",
            ],
            "optional": [],
            "purpose": "계좌이동 신청인 확인과 해지 대상 출금계좌 특정",
        },
    },
    shares={
        "receipt_number": {
            "to": ["*"],
            "reason": "접수 사실은 피해자와 관계 기관 어디에나 제시할 수 있다",
        },
        "fraud_account.bank": {
            "to": ["suspend_fraud_account"],
            "reason": "지급정지를 요청할 입금은행을 특정하기 위해서만 넘긴다 (법 제3조제4항)",
        },
        "fraud_account.account_number": {
            "to": ["suspend_fraud_account"],
            "reason": "지급정지 대상 계좌를 특정하기 위해서만 넘긴다 — 그 밖의 목적으로는 제공하지 않는다",
        },
        "autopay_summary.count": {
            "to": ["transfer_in_autopay"],
            "reason": "옮겨 받을 은행이 등록 건수를 대조할 수 있어야 한다 — 그 밖의 기관에는 넘기지 않는다",
        },
        "autopay_summary.monthly_total_krw": {
            "to": ["transfer_in_autopay"],
            "reason": "옮겨 받을 은행이 출금 규모를 확인할 수 있어야 한다 — 그 밖의 기관에는 넘기지 않는다",
        },
    },
)

CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "suspicious": {"type": "boolean"},
        "suspicious_transfer_ids": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["suspicious", "suspicious_transfer_ids", "reason", "confidence"],
    "additionalProperties": False,
}

CLAIM_SCHEMA = {
    "type": "object",
    "properties": {
        "damage_summary": {"type": "string"},
        "claim_reason_statement": {"type": "string"},
    },
    "required": ["damage_summary", "claim_reason_statement"],
    "additionalProperties": False,
}

CHECK_SYSTEM = (
    "너는 은행의 피해의심거래탐지 담당자다. 주어진 계좌의 평소 패턴과 최근 이체 내역만 보고 "
    "전기통신금융사기 의심 거래를 가려낸다. 주어진 거래 id 외의 id 를 만들지 마라."
)
CLAIM_SYSTEM = (
    "너는 은행의 피해구제 신청 접수 담당자다. 피해자가 구술한 내용을 "
    "「피해구제신청서」(별지 제1호서식)의 신청내용 문단으로 정돈한다. "
    "접수번호·조치 여부·시한은 네가 정하지 않는다."
)


def _mask_number(number: str) -> str:
    return number[:3] + "*" * max(len(number) - 7, 0) + number[-4:]


def _mask_name(name: str) -> str:
    return name[0] + "*" * (len(name) - 2) + name[-1] if len(name) > 2 else name[0] + "*"


def _occurred_at(transfer: dict) -> str:
    day = date.today() - timedelta(days=transfer["days_ago"])
    hour, minute = (int(part) for part in transfer["time"].split(":"))
    return datetime.combine(day, time(hour, minute)).astimezone().isoformat(timespec="seconds")


def _public_transfer(transfer: dict) -> dict:
    """이체 1건을 외부에 내보낼 형태로 줄인다 — 상세는 은행 안에 남긴다 (ADR-004)."""
    return {
        "id": transfer["id"],
        "occurred_at": _occurred_at(transfer),
        "amount_krw": transfer["amount_krw"],
        "kind": transfer["kind"],
        "channel": transfer["channel"],
        "counterparty_masked": _mask_name(transfer["counterparty"]),
        "counterparty_bank": transfer.get("counterparty_bank"),
        "first_time_counterparty": transfer.get("first_time_counterparty", False),
    }


def _fraud_account_for(payload: dict) -> dict:
    """허브가 아는 발생시각·금액으로 은행 내부 이체를 특정한다 (ADR-004)."""
    damage_transfer = payload.get("damage_transfer")
    if not isinstance(damage_transfer, dict):
        return {"matched": False}

    occurred_at = damage_transfer.get("occurred_at")
    amount_krw = damage_transfer.get("amount_krw")
    transfer = next(
        (
            item
            for item in _DATA["transfers"]
            if _same_local_time(_occurred_at(item), occurred_at)
            and item["amount_krw"] == amount_krw
        ),
        None,
    )
    if transfer is None or not transfer.get("counterparty_account"):
        return {"matched": False}

    return {
        "matched": True,
        "bank": transfer.get("counterparty_bank"),
        "account_number": transfer["counterparty_account"],
        "holder_masked": _mask_name(transfer["counterparty"]),
        "occurred_at": _occurred_at(transfer),
        "amount_krw": transfer["amount_krw"],
    }


def _same_local_time(expected: str, received: object) -> bool:
    """A2A가 오프셋을 생략해도 은행이 기록한 현지 일시와 같은지 비교한다."""
    if not isinstance(received, str):
        return False
    try:
        return datetime.fromisoformat(expected).replace(tzinfo=None) == datetime.fromisoformat(
            received
        ).replace(tzinfo=None)
    except ValueError:
        return False


def _digits(value: object) -> str:
    """계좌번호는 기관마다 표기가 다르다 — 숫자만 남겨 대조한다."""
    return "".join(char for char in str(value) if char.isdigit())


def _autopay_account_for(payload: dict) -> dict | None:
    """신청인 본인의 출금계좌를 은행 안에서 찾는다 — 허브는 계좌 상세를 모른다 (ADR-004)."""
    source = payload["source_account"]
    if not isinstance(source, dict):
        return None

    number = _digits(source.get("account_number"))
    return next(
        (
            account
            for account in _AUTOPAY["accounts"]
            if _digits(account["account_number"]) == number
            and account["holder"] == payload["applicant_name"]
            and account["birth_date"] == payload["applicant_birth_date"]
        ),
        None,
    )


class BankAExecutor(BatonAgentExecutor):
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
        if skill_id == "check_suspicious_transfer":
            return await self._check_suspicious_transfer(payload)
        if skill_id == "transfer_out_autopay":
            return self._transfer_out_autopay(payload)
        return await self._file_relief_claim(payload)

    async def _check_suspicious_transfer(self, payload: dict) -> dict:
        customer = _DATA["customer"]
        if payload.get("account_id") != customer["account_id"]:
            return {"account_found": False, "institution": _DATA["institution"]}

        transfers = _DATA["transfers"]
        verdict = await llm.ask_structured(
            system=CHECK_SYSTEM,
            user=json.dumps(
                {"baseline": _DATA["baseline"], "transfers": transfers},
                ensure_ascii=False,
            ),
            schema=CHECK_SCHEMA,
        )

        # LLM 이 돌려준 id 는 보유 데이터와 대조해서만 쓴다 — 지어낸 id 는 버린다
        by_id = {transfer["id"]: transfer for transfer in transfers}
        matched = [by_id[tid] for tid in verdict["suspicious_transfer_ids"] if tid in by_id]
        suspicious = bool(verdict["suspicious"]) and bool(matched)

        return {
            "account_found": True,
            "institution": _DATA["institution"],
            "account": {
                "masked_number": _mask_number(customer["account_number"]),
                "holder_masked": _mask_name(customer["holder"]),
                "product": customer["product"],
            },
            "reviewed_transfers": len(transfers),
            "suspicious": suspicious,
            "suspicious_transfers": [_public_transfer(transfer) for transfer in matched],
            "assessment": {
                "reason": verdict["reason"],
                "confidence": verdict["confidence"],
            },
            "temporary_measure": {
                "applied": suspicious,
                "timing": "지체 없이",
                "legal_basis": "법 제2조의5제1항제1호·제2항",
                "note": "본인확인 결과 피해의심거래계좌가 아니면 임시조치는 해제된다 (법 제2조의5제3항)",
            },
        }

    async def _file_relief_claim(self, payload: dict) -> dict:
        missing = [field for field in REQUIRED_CLAIM_FIELDS if not payload.get(field)]
        if missing:
            return {
                "accepted": False,
                "missing_fields": missing,
                "rejected_reason": "전화·구술 신청 시 확인해야 하는 항목이 빠졌다 (시행령 제3조제2항 전단)",
            }

        statement = await llm.ask_structured(
            system=CLAIM_SYSTEM,
            user=json.dumps(
                {
                    "damage_detail": payload["damage_detail"],
                    "claim_reason": payload["claim_reason"],
                },
                ensure_ascii=False,
            ),
            schema=CLAIM_SCHEMA,
        )

        received_at = datetime.now().astimezone().isoformat(timespec="seconds")
        return {
            "accepted": True,
            "receipt_number": self._issue_receipt_number(),
            "received_at": received_at,
            "channel": "verbal",  # 시행령 제3조제1항 단서 — 긴급 시 전화·구술 신청
            "applicant_masked": _mask_name(payload["victim_name"]),
            "form_summary": {
                "damage_summary": statement["damage_summary"],
                "claim_reason_statement": statement["claim_reason_statement"],
            },
            "fraud_account": _fraud_account_for(payload),
            "suspension": {
                "applied": True,
                "timing": "즉시",
                "scope": "사기이용계좌 전부",
                "legal_deadline_days": None,  # 법령은 "즉시"만 규정 (PROCESS.md 미확인 #18)
                "ledger_recorded": True,
                "legal_basis": "법 제4조제1항제1호",
            },
            "written_submission": {
                "days": 3,
                "unit": "business_days",
                "basis": "피해구제를 신청한 날",
                "basis_date": received_at[:10],
                "required_attachment": "피해자의 신분증 사본 1부",
                "legal_basis": "시행령 제3조제2항 후단",
                "grace_days": 14,
                "grace_unit": "calendar_days",
                "grace_legal_basis": "시행령 제3조제3항",
            },
            "downstream_request": {
                "to": "입금은행(사기이용계좌 관리 금융회사)",
                "form": "별지 제2호서식 지급정지요청서(금융회사용)",
                "attachment": "피해자의 피해구제 신청서류 사본 1부",
                "legal_basis": "법 제3조제4항",
                "deadline_days": None,  # 요청 자체의 기한 규정 없음 (PROCESS.md 미확인 #24)
            },
        }

    def _transfer_out_autopay(self, payload: dict) -> dict:
        """계좌이동 해지 접수. 정해진 항목을 대조하는 일이라 LLM 판단이 끼어들 자리가 없다."""
        missing = [field for field in REQUIRED_TRANSFER_OUT_FIELDS if not payload.get(field)]
        if missing:
            return {
                "accepted": False,
                "missing_fields": missing,
                "rejected_reason": "신청인 확인과 해지 대상 출금계좌 특정에 필요한 항목이 빠졌다",
            }

        account = _autopay_account_for(payload)
        if account is None:
            return {
                "accepted": False,
                "account_found": False,
                "rejected_reason": "신청인 명의의 출금계좌를 이 은행에서 찾지 못했다",
            }

        autopay = list(account["autopay"])
        if not autopay:
            return {
                "accepted": False,
                "account_found": True,
                "rejected_reason": "이 출금계좌에 해지할 자동이체가 없다",
            }

        termination = _AUTOPAY["termination"]
        received_at = datetime.now().astimezone().isoformat(timespec="seconds")
        # 접수와 동시에 해지한다 — 이 줄이 없으면 다음 조회에 같은 자동이체가 그대로 남는다
        account["autopay"] = []
        return {
            "accepted": True,
            "receipt_number": self._issue_receipt_number(),
            "received_at": received_at,
            "institution": _AUTOPAY["institution"],
            "account_found": True,
            "applicant_masked": _mask_name(payload["applicant_name"]),
            "source_account": {
                "masked_number": _mask_number(account["account_number"]),
                "product": account["product"],
            },
            # 건수·합계만 내보낸다 — 수취인·수취계좌·납부자번호는 은행 안에 남는다 (ADR-004)
            "autopay_summary": {
                "count": len(autopay),
                "monthly_total_krw": sum(item["amount_krw"] for item in autopay),
            },
            # 해지 뒤 이 계좌에 남은 자동이체 — 접수만 한 것이 아님을 요청자가 대조할 수 있다
            "remaining_count": len(account["autopay"]),
            "termination": {
                "scheduled_at": (
                    date.today() + timedelta(days=termination["lead_days"])
                ).isoformat(),
                "scope": termination["scope"],
                "legal_deadline_days": None,  # 계좌이동은 법정 시한이 있는 절차가 아니다
                "note": termination["note"],
            },
        }


EXECUTOR_CLASS = BankAExecutor


def create_app(*, base_url: str) -> FastAPI:
    card = build_agent_card(
        name=NAME,
        description=DESCRIPTION,
        base_url=base_url,
        mount_path=MOUNT_PATH,
        skills=SKILLS,
        extensions=[POLICY],
    )
    return create_agent_app(card=card, executor=BankAExecutor())
