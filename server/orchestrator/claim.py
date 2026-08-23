"""저장된 프로필과 진단 사실로 기관별 신청 payload를 결정론적으로 조립한다."""

from datetime import datetime

from server.orchestrator import diagnosis, profile, work
from server.orchestrator.routing import Selection
from server.orchestrator.work import WorkKind


FRAUD_TYPES: dict[str, dict] = {
    "prosecutor_impersonation": {
        "label": "검찰·수사기관 사칭",
        "statement": "검찰 또는 수사기관을 사칭한 연락에 속아 이체했다",
    },
    "loan_impersonation": {
        "label": "대출기관 사칭",
        "statement": "대출기관을 사칭한 연락에 속아 이체했다",
    },
    "acquaintance_impersonation": {
        "label": "가족·지인 사칭",
        "statement": "가족 또는 지인을 사칭한 연락에 속아 이체했다",
    },
}

SUPPORTED_DELEGATIONS = {
    ("bank-a", "file_relief_claim"),
    ("fss-relief", "draft_relief_application"),
    ("credit-guard", "register_identity_theft_block"),
    ("bank-b", "suspend_fraud_account"),
}


def build_payloads(
    *, session_id: str, selections: list[Selection], fraud_type: str
) -> dict[str, dict]:
    fraud = FRAUD_TYPES.get(fraud_type)
    if fraud is None:
        raise ValueError(f"알 수 없는 사기 유형이다: {fraud_type}")

    stored = profile.load_profile(session_id)
    if stored is None:
        raise ValueError(f"세션 {session_id} 의 프로필이 없다 — 마이데이터 수신이 먼저다")

    card = _diagnosis_card(session_id)
    transaction = card.get("transaction")
    if not card.get("suspicious") or not isinstance(transaction, dict):
        raise ValueError(f"세션 {session_id} 의 이상거래 진단 카드가 없다")

    payloads: dict[str, dict] = {}
    for selection in selections:
        if (selection.agent_id, selection.skill_id) not in SUPPORTED_DELEGATIONS:
            raise ValueError(
                f"지원하지 않는 위임 선택이다: {selection.agent_id}/{selection.skill_id}"
            )
        if selection.agent_id == "bank-a":
            payloads[selection.agent_id] = _bank_a(stored, transaction, fraud)
        elif selection.agent_id == "fss-relief":
            payloads[selection.agent_id] = _fss_relief(stored, transaction, fraud)
        elif selection.agent_id == "credit-guard":
            payloads[selection.agent_id] = _credit_guard(stored)
        elif selection.agent_id == "bank-b":
            payloads[selection.agent_id] = _bank_b(stored, transaction, fraud)
    return payloads


def _diagnosis_card(session_id: str) -> dict:
    diagnosed = next(
        (item for item in work.list_works(session_id) if item.kind is WorkKind.DIAGNOSIS),
        None,
    )
    if diagnosed is None:
        raise ValueError(f"세션 {session_id} 의 진단 Work가 없다")
    return diagnosed.detail


def _bank_a(stored: dict, transaction: dict, fraud: dict) -> dict:
    holder = stored["holder"]
    fact = _transfer_fact(stored, transaction)
    return {
        "victim_name": holder["name"],
        "victim_birth_date": holder["birth_date"],
        "victim_contact": holder["mobile"],
        "victim_address": holder["address"],
        "damage_detail": fact,
        "claim_reason": f"{fraud['statement']}. {fact} 피해에 대해 피해구제를 신청한다.",
        "damage_transfer": {
            "occurred_at": transaction["occurred_at"],
            "amount_krw": transaction["amount_krw"],
        },
    }


def _fss_relief(stored: dict, transaction: dict, fraud: dict) -> dict:
    holder = stored["holder"]
    account = _primary_account(stored)
    transfer = {
        "bank": stored["institution_name"],
        "product": account["prod_name"],
        "account_number": account["account_num"],
        "holder": holder["name"],
        "occurred_at": transaction["occurred_at"],
        "amount_krw": transaction["amount_krw"],
    }
    return {
        "victim": {
            "name": holder["name"],
            "birth_date": holder["birth_date"],
            "address": holder["address"],
            "phone": holder["phone"],
            "mobile": holder["mobile"],
            "email": holder["email"],
        },
        "transfer": transfer,
        "refund_account": {
            "bank": stored["institution_name"],
            "account_number": account["account_num"],
            "holder": holder["name"],
        },
        "claim_reason": f"{fraud['statement']}. {_transfer_fact(stored, transaction)}",
    }


def _credit_guard(stored: dict) -> dict:
    holder = stored["holder"]
    return {
        "name": holder["name"],
        "resident_registration_number": holder["resident_registration_number"],
        "mobile_phone": holder["mobile"],
        "phone": holder["phone"],
    }


def _bank_b(stored: dict, transaction: dict, fraud: dict) -> dict:
    holder = stored["holder"]
    return {
        "request_reason": f"{fraud['statement']}. {_transfer_fact(stored, transaction)}",
        "victim": {
            "name": holder["name"],
            "birth_date": holder["birth_date"],
            "contact": holder["mobile"],
        },
        "deposit": {
            "occurred_at": transaction["occurred_at"],
            "amount_krw": transaction["amount_krw"],
        },
    }


def _primary_account(stored: dict) -> dict:
    number = stored["primary_account_num"]
    account = next((item for item in stored["accounts"] if item["account_num"] == number), None)
    if account is None:
        raise ValueError("프로필의 주계좌를 계좌 목록에서 찾을 수 없다")
    return account


def _transfer_fact(stored: dict, transaction: dict) -> str:
    occurred_at = datetime.fromisoformat(transaction["occurred_at"])
    return (
        f"{occurred_at:%Y년 %m월 %d일 %H:%M} {stored['institution_name']}에서 "
        f"{diagnosis.format_krw(transaction['amount_krw'])}을 이체했다."
    )
