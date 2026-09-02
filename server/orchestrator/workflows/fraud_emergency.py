"""보이스피싱 긴급 대응 workflow 선언."""

from datetime import date, datetime
from statistics import median

from server.orchestrator.workflows import (
    Bind,
    Choice,
    PayloadContext,
    Relay,
    Step,
    UserTask,
    WorkflowDef,
)

WITHDRAWAL = "02"
RECURRING_CLASS = "자동이체"
OUTLIER_MULTIPLIER = 3.0
MIN_SIGNALS = 2
SIGNAL_LABELS = {
    "amount_outlier": "평소 최대 출금액을 크게 넘는 금액",
    "first_time_counterparty": "조회 기간에 처음 나타난 이체 상대",
    "non_recurring_channel": "정기 이체가 아닌 채널",
    "same_day": "오늘 발생",
}
FRAUD_TYPES = {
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


def detect_fraud_transfer(stored: dict) -> dict | None:
    """저장 프로필에서 이상거래를 찾아 진단 카드를 만든다.

    성립하지 않으면 None을 돌려준다.
    """
    transactions = stored["transactions"]
    withdrawals = [item for item in transactions if item["trans_type"] == WITHDRAWAL]
    base_date = datetime.fromisoformat(stored["fetched_at"]).date()
    period = stored["period"]
    flagged, signals = _flag(
        withdrawals, transactions=transactions, base_date=base_date, period=period
    )
    card = _card(flagged, signals, withdrawals=withdrawals, base_date=base_date, period=period)
    return card if card["suspicious"] else None


def _flag(
    withdrawals: list[dict], *, transactions: list[dict], base_date: date, period: dict
) -> tuple[dict | None, list[dict]]:
    candidates = []
    for index, transaction in enumerate(withdrawals):
        signals = _signals(
            transaction,
            peers=[
                other["trans_amt"]
                for position, other in enumerate(withdrawals)
                if position != index
            ],
            transactions=transactions,
            base_date=base_date,
            period=period,
        )
        is_outlier = any(signal["id"] == "amount_outlier" for signal in signals)
        if is_outlier and len(signals) >= MIN_SIGNALS:
            candidates.append((transaction, signals))
    if not candidates:
        return None, []
    return max(candidates, key=lambda candidate: candidate[0]["trans_amt"])


def _signals(
    transaction: dict,
    *,
    peers: list[int],
    transactions: list[dict],
    base_date: date,
    period: dict,
) -> list[dict]:
    signals = []
    amount = transaction["trans_amt"]
    usual_max = max(peers, default=0)
    if peers and amount >= usual_max * OUTLIER_MULTIPLIER:
        signals.append(
            _signal("amount_outlier", {"amount_krw": amount, "usual_max_krw": usual_max})
        )
    memo = transaction.get("trans_memo", "")
    if memo and _memo_count(transactions, memo) == 1:
        signals.append(_signal("first_time_counterparty", {"period": period}))
    trans_class = transaction["trans_class"]
    if trans_class != RECURRING_CLASS:
        signals.append(_signal("non_recurring_channel", {"trans_class": trans_class}))
    occurred_at = _occurred_at(transaction)
    if occurred_at.date() == base_date:
        signals.append(_signal("same_day", {"occurred_at": occurred_at.isoformat()}))
    return signals


def _signal(signal_id: str, evidence: dict) -> dict:
    return {"id": signal_id, "label": SIGNAL_LABELS[signal_id], "evidence": evidence}


def _memo_count(transactions: list[dict], memo: str) -> int:
    return sum(1 for transaction in transactions if transaction.get("trans_memo") == memo)


def _card(
    flagged: dict | None,
    signals: list[dict],
    *,
    withdrawals: list[dict],
    base_date: date,
    period: dict,
) -> dict:
    peers = [item["trans_amt"] for item in withdrawals if item is not flagged]
    return {
        # 모든 workflow 의 진단 카드가 지켜야 하는 공통 계약 — 허브가 읽는 것은 이 셋뿐이다
        # (workflow_id 는 허브가 채운다). 아래 키들은 사기 진단 고유의 근거다.
        "title": _title(flagged),
        "summary": _summary(
            flagged, base_date=base_date, reviewed_count=len(withdrawals)
        ),
        "actionable": flagged is not None,
        "suspicious": flagged is not None,
        "transaction": _transaction(flagged) if flagged else None,
        "signals": signals,
        "baseline": {
            "withdrawal_max_krw": max(peers, default=0),
            "withdrawal_median_krw": round(median(peers)) if peers else 0,
            "reviewed_count": len(withdrawals),
            "period": period,
        },
        "confidence": _confidence(len(signals)),
    }


def _transaction(transaction: dict) -> dict:
    return {
        "occurred_at": _occurred_at(transaction).isoformat(),
        "amount_krw": transaction["trans_amt"],
        "channel": transaction["trans_class"],
        "counterparty_masked": mask_counterparty(transaction.get("trans_memo", "")),
    }


def _confidence(signal_count: int) -> str:
    if signal_count >= 4:
        return "high"
    if signal_count == 3:
        return "medium"
    return "low"


def _title(flagged: dict | None) -> str:
    return "⚠ 이상거래 의심" if flagged is not None else "이상거래 없음"


def _summary(flagged: dict | None, *, base_date: date, reviewed_count: int) -> str:
    if flagged is None:
        return f"최근 출금 {reviewed_count}건이 평소 패턴 안에 있다"
    occurred_at = _occurred_at(flagged)
    when = (
        "오늘"
        if occurred_at.date() == base_date
        else f"{occurred_at.month}월 {occurred_at.day}일"
    )
    return (
        f"{when} {occurred_at:%H:%M}"
        f" {format_krw(flagged['trans_amt'])} 이체 — 평소 패턴과 다름"
    )


def _occurred_at(transaction: dict) -> datetime:
    return datetime.strptime(transaction["trans_dtime"], "%Y%m%d%H%M%S")


def format_krw(amount: int) -> str:
    if amount % 10_000 == 0:
        return f"{amount // 10_000:,}만원"
    return f"{amount:,}원"


def mask_counterparty(name: str) -> str:
    if len(name) <= 1:
        return "*"
    if len(name) == 2:
        return f"{name[0]}*"
    return f"{name[0]}{'*' * (len(name) - 2)}{name[-1]}"


def build_relief_claim_payload(ctx: PayloadContext) -> dict:
    holder = ctx.profile["holder"]
    fact = _transfer_fact(ctx)
    return {
        "victim_name": holder["name"],
        "victim_birth_date": holder["birth_date"],
        "victim_contact": holder["mobile"],
        "victim_address": holder["address"],
        "damage_detail": fact,
        "claim_reason": (
            f"{ctx.choice['statement']}. {fact} 피해에 대해 피해구제를 신청한다."
        ),
        "damage_transfer": {
            "occurred_at": _transaction_of(ctx)["occurred_at"],
            "amount_krw": _transaction_of(ctx)["amount_krw"],
        },
    }


def build_draft_payload(ctx: PayloadContext) -> dict:
    holder = ctx.profile["holder"]
    account = _primary_account(ctx.profile)
    return {
        "victim": {
            "name": holder["name"], "birth_date": holder["birth_date"],
            "address": holder["address"], "phone": holder["phone"],
            "mobile": holder["mobile"], "email": holder["email"],
        },
        "transfer": {
            "bank": ctx.profile["institution_name"], "product": account["prod_name"],
            "account_number": account["account_num"], "holder": holder["name"],
            "occurred_at": _transaction_of(ctx)["occurred_at"],
            "amount_krw": _transaction_of(ctx)["amount_krw"],
        },
        "refund_account": {
            "bank": ctx.profile["institution_name"], "account_number": account["account_num"],
            "holder": holder["name"],
        },
        "claim_reason": f"{ctx.choice['statement']}. {_transfer_fact(ctx)}",
    }


def build_block_payload(ctx: PayloadContext) -> dict:
    holder = ctx.profile["holder"]
    return {
        "name": holder["name"],
        "resident_registration_number": holder["resident_registration_number"],
        "mobile_phone": holder["mobile"],
        "phone": holder["phone"],
        "address": holder["address"],
    }


def build_suspend_payload(ctx: PayloadContext) -> dict:
    holder = ctx.profile["holder"]
    return {
        "request_reason": f"{ctx.choice['statement']}. {_transfer_fact(ctx)}",
        "victim": {
            "name": holder["name"],
            "birth_date": holder["birth_date"],
            "contact": holder["mobile"],
        },
        "deposit": {
            "occurred_at": _transaction_of(ctx)["occurred_at"],
            "amount_krw": _transaction_of(ctx)["amount_krw"],
        },
    }


def _primary_account(stored: dict) -> dict:
    number = stored["primary_account_num"]
    account = next((item for item in stored["accounts"] if item["account_num"] == number), None)
    if account is None:
        raise ValueError("프로필의 주계좌를 계좌 목록에서 찾을 수 없다")
    return account


def _transaction_of(ctx: PayloadContext) -> dict:
    return ctx.diagnosis["transaction"]


def _transfer_fact(ctx: PayloadContext) -> str:
    transaction = _transaction_of(ctx)
    occurred_at = datetime.fromisoformat(transaction["occurred_at"])
    return (
        f"{occurred_at:%Y년 %m월 %d일 %H:%M} {ctx.profile['institution_name']}에서 "
        f"{format_krw(transaction['amount_krw'])}을 이체했다."
    )


WORKFLOW = WorkflowDef(
    id="fraud_emergency",
    title="보이스피싱 긴급 대응",
    trigger=detect_fraud_transfer,
    choice=Choice(key="fraud_type", question="사기 유형", options=FRAUD_TYPES),
    # 경찰은 A2A 대상이 아니다 — 신고는 위임이 아니라 사용자가 직접 하는 일이다
    user_tasks=(
        UserTask(
            kind="police_report",
            title="경찰 신고(112) — 접수번호 입력 필요",
            detail={"contact": "112", "report_number_required": True},
        ),
    ),
    steps=(
        Step(
            id="relief_claim", capability="file_relief_claim", bind=Bind.profile_institution(),
            reason=(
                "피해금이 빠져나간 송금은행이자 피해구제 신청의 법정 접수처다"
                " (법 제3조제1항·제4조제1항)"
            ),
            payload=build_relief_claim_payload, deadline_spec="T1",
        ),
        Step(
            id="relief_draft", capability="draft_relief_application", bind=Bind.any(),
            reason=(
                "피해구제 신청서(별지 제1호서식) 초안과 법정 시한을 제공한다 —"
                " 접수는 금융회사 소관이다 (법 제5·9·10조)"
            ),
            payload=build_draft_payload,
        ),
        Step(
            id="identity_block", capability="register_identity_theft_block", bind=Bind.any(),
            structured_only=True,
            reason="유출된 개인정보로 인한 추가 명의도용을 차단한다",
            payload=build_block_payload,
        ),
        Step(
            id="suspend", capability="suspend_fraud_account",
            bind=Bind.from_reply(
                "relief_claim", "fraud_account.bank", role="은행A가 확인한 수취은행"
            ),
            depends_on="relief_claim",
            relay=Relay(
                from_step="relief_claim", institution_to="requester_institution",
                fields={
                    "receipt_number": "requester_receipt_number",
                    "fraud_account.bank": "target_account.bank",
                    "fraud_account.account_number": "target_account.account_number",
                },
            ),
            reason=(
                "사기이용계좌를 관리하는 입금은행이다. 요청 주체는 피해자가 아니라"
                " 송금은행이므로 은행A 접수번호를 받아 요청한다 (법 제3조제4항)"
            ),
            payload=build_suspend_payload,
        ),
    ),
)
