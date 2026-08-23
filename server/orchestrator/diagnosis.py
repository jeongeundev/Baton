"""이상거래 진단 — 규칙 기반·결정론적.

여기에는 모델 호출이 없다. 진단 카드는 심사 시연의 첫 장면이고, 같은 프로필이면 몇 번을 돌려도
같은 카드가 나와야 한다 — 재현되지 않는 판단은 데모 리스크다.

보는 것은 마이데이터 요약 프로필뿐이다. 은행A 의 이상거래 확인은 착수 동의 이후의 위임 소관이고,
허브가 요약만으로 먼저 발견해야 "묻기 전에 발견"이 성립한다 (PRD 심사자 여정 2, ADR-004).

기준일은 date.today() 가 아니라 프로필의 fetched_at 이다 — 저장된 프로필과 시점이 어긋나면
same_day 신호가 조회 시각에 따라 켜졌다 꺼진다.
"""

from dataclasses import dataclass
from datetime import date, datetime
from statistics import median

from server.orchestrator import audit, profile, work
from server.orchestrator.work import Work, WorkKind, WorkStatus

# 은행-004 거래유형 코드 — 진단이 보는 것은 나간 돈뿐이다
WITHDRAWAL = "02"

# 정기 이체는 평소 패턴 그 자체다. 사기 이체는 사람이 그 자리에서 만드는 거래라 여기 속하지 않는다
RECURRING_CLASS = "자동이체"

# 합성 데이터의 정기 출금 최대는 650,000원, 이상거래는 4,980,000원(7.6배)이다.
# 3.0 은 그 사이에서 여유 있게 잡은 값 — 생활비 이체(180,000)가 월세(650,000)를 기준으로
# 켜지지 않고, 이상거래는 확실히 켜진다.
OUTLIER_MULTIPLIER = 3.0

# 금액 하나만으로는 지목하지 않는다 — 큰 금액이 곧 사기는 아니다. 최소 1개의 정황이 더 필요하다.
MIN_SIGNALS = 2

# 신호 라벨은 여기 한 곳에만 둔다 (work.STATUS_LABELS 와 같은 이유)
SIGNAL_LABELS: dict[str, str] = {
    "amount_outlier": "평소 최대 출금액을 크게 넘는 금액",
    "first_time_counterparty": "조회 기간에 처음 나타난 이체 상대",
    "non_recurring_channel": "정기 이체가 아닌 채널",
    "same_day": "오늘 발생",
}


@dataclass(frozen=True)
class DiagnosisResult:
    card: dict
    work: Work | None  # suspicious 가 아니면 Work 를 만들지 않는다


def diagnose(session_id: str) -> DiagnosisResult:
    """저장된 요약 프로필에서 이상거래를 찾아 진단 카드를 만든다."""
    stored = profile.load_profile(session_id)
    if stored is None:
        # 받지 못한 것을 "이상 없음"으로 답하면 사용자는 진단받았다고 믿는다
        raise ValueError(f"세션 {session_id} 의 프로필이 없다 — 마이데이터 수신이 먼저다")

    existing = next(
        (item for item in work.list_works(session_id) if item.kind is WorkKind.DIAGNOSIS),
        None,
    )
    if existing is not None:
        return DiagnosisResult(card=existing.detail, work=existing)

    transactions = stored["transactions"]
    withdrawals = [
        transaction for transaction in transactions if transaction["trans_type"] == WITHDRAWAL
    ]
    base_date = datetime.fromisoformat(stored["fetched_at"]).date()
    period = stored["period"]

    flagged, signals = _flag(
        withdrawals, transactions=transactions, base_date=base_date, period=period
    )
    card = _card(flagged, signals, withdrawals=withdrawals, base_date=base_date, period=period)

    created = (
        work.create_work(
            session_id=session_id,
            kind=WorkKind.DIAGNOSIS,
            title=card["summary"],
            status=WorkStatus.DIAGNOSED,
            detail=card,
        )
        if card["suspicious"]
        else None
    )

    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DIAGNOSED,
        # 값이 아니라 판단의 근거만 남긴다 — 금액·적요는 Work 카드가 갖는다
        detail={
            "suspicious": card["suspicious"],
            "confidence": card["confidence"],
            "signals": [signal["id"] for signal in card["signals"]],
            "reviewed_count": card["baseline"]["reviewed_count"],
        },
        work_id=created.id if created else None,
    )

    return DiagnosisResult(card=card, work=created)


def _flag(
    withdrawals: list[dict], *, transactions: list[dict], base_date: date, period: dict
) -> tuple[dict | None, list[dict]]:
    """지목할 출금 1건과 그 신호들. 후보가 없으면 (None, [])."""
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
        # 금액 신호는 필수다: 그것 없이 켜지는 신호들(처음 보는 상대·비정기 채널)은
        # 평범한 일상 거래에서도 흔히 함께 켜진다
        outlier = any(signal["id"] == "amount_outlier" for signal in signals)
        if outlier and len(signals) >= MIN_SIGNALS:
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
    """신호는 각각 독립적으로 켜고 끈다 — 하나가 꺼져도 나머지 판단은 그대로다."""
    signals = []

    amount = transaction["trans_amt"]
    usual_max = max(peers, default=0)
    # 비교할 출금이 없으면 "평소"가 없다 — 한 건뿐인 출금을 이상하다고 부를 근거는 없다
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
    # "평소"는 지목된 1건을 뺀 나머지 출금이다. 지목된 것이 없으면 전부가 평소다.
    peers = [
        transaction["trans_amt"] for transaction in withdrawals if transaction is not flagged
    ]

    return {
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
        "summary": _summary(flagged, base_date=base_date, reviewed_count=len(withdrawals)),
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


def _summary(flagged: dict | None, *, base_date: date, reviewed_count: int) -> str:
    if flagged is None:
        return f"이상거래 없음 — 최근 출금 {reviewed_count}건이 평소 패턴 안에 있다"

    occurred_at = _occurred_at(flagged)
    same_day = occurred_at.date() == base_date
    when = "오늘" if same_day else f"{occurred_at.month}월 {occurred_at.day}일"
    return (
        f"⚠ 이상거래 의심: {when} {occurred_at:%H:%M}"
        f" {format_krw(flagged['trans_amt'])} 이체 — 평소 패턴과 다름"
    )


def _occurred_at(transaction: dict) -> datetime:
    return datetime.strptime(transaction["trans_dtime"], "%Y%m%d%H%M%S")


def format_krw(amount: int) -> str:
    """4_980_000 → "498만원". 만원으로 떨어지지 않으면 원 단위로 적는다 — 반올림은 사실을 흐린다."""
    if amount % 10_000 == 0:
        return f"{amount // 10_000:,}만원"
    return f"{amount:,}원"


def mask_counterparty(name: str) -> str:
    """박지훈 → 박*훈. 가운데를 가린다. 두 글자면 뒷글자만 남기지 않는다."""
    if len(name) <= 1:
        return "*"
    if len(name) == 2:
        return f"{name[0]}*"
    return f"{name[0]}{'*' * (len(name) - 2)}{name[-1]}"
