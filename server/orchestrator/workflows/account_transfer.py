"""계좌이동(자동이체 출금계좌 변경) workflow 선언.

사기 대응과 달리 사용자에게 물을 것도(Choice), 사용자가 직접 해야 할 일도(UserTask) 없다 —
프로필에서 옮길 수 있는 자동이체가 보이면 그대로 두 기관에 위임한다.

fraud_emergency 의 상수·헬퍼를 가져오지 않는다. workflow 끼리 결합되면 "workflow 파일 하나로
다른 기관 조합이 발견·실행된다"(ADR-015)는 주장이 성립하지 않는다.
"""

from datetime import datetime

from server.orchestrator.workflows import (
    Bind,
    PayloadContext,
    Relay,
    Step,
    WorkflowDef,
)

# 마이데이터 표준 거래내역의 값 (은행-004). 이 파일이 스스로 선언한다.
WITHDRAWAL = "02"
AUTOPAY_CLASS = "자동이체"

# 같은 memo 는 매달 반복되므로 memo 단위로 센다. 1건이면 옮길 유인이 약하다.
MIN_TRANSFERABLE_COUNT = 2


def detect_transferable_autopays(stored: dict) -> dict | None:
    """저장 프로필에서 다른 은행으로 옮길 수 있는 자동이체를 찾는다. 없으면 None."""
    autopays = [
        transaction
        for transaction in stored["transactions"]
        if transaction["trans_type"] == WITHDRAWAL
        and transaction["trans_class"] == AUTOPAY_CLASS
        and transaction.get("trans_memo")
    ]
    items = _by_memo(autopays)
    if len(items) < MIN_TRANSFERABLE_COUNT:
        return None

    monthly_total = sum(item["amount_krw"] for item in items)
    account = _source_account(stored)
    return {
        # 모든 workflow 의 진단 카드가 지켜야 하는 공통 계약 — 허브가 읽는 것은 이 셋뿐이다
        # (workflow_id 는 허브가 채운다). 아래 키들은 계좌이동 진단 고유의 근거다.
        "title": "자동이체 출금계좌를 옮길 수 있다",
        "summary": (
            f"{stored['institution_name']} 계좌에서 매달 {len(items)}건"
            f" · {_format_krw(monthly_total)}이 자동이체로 빠져나간다"
            " — 다른 은행으로 한 번에 옮길 수 있다"
        ),
        "actionable": True,
        "count": len(items),
        "monthly_total_krw": monthly_total,
        "items": items,
        "source_account": {
            "bank": stored["institution_name"],
            "product": account["prod_name"],
            # 계좌번호 원문은 카드에 싣지 않는다 — payload builder 가 프로필에서 직접 읽는다
            "account_masked": _mask_account_number(account["account_num"]),
        },
        "period": stored["period"],
    }


def _by_memo(autopays: list[dict]) -> list[dict]:
    """같은 memo 의 매달 반복을 한 항목으로 묶는다. 금액은 가장 최근 회차의 것을 쓴다."""
    grouped: dict[str, list[dict]] = {}
    for transaction in autopays:
        grouped.setdefault(transaction["trans_memo"], []).append(transaction)

    items = []
    for memo, occurrences in grouped.items():
        latest = max(occurrences, key=lambda item: item["trans_dtime"])
        items.append(
            {
                "name": memo,
                "amount_krw": latest["trans_amt"],
                "occurrences": len(occurrences),
                "last_withdrawn_at": _occurred_at(latest).isoformat(),
            }
        )
    # 금액 내림차순 — 실행마다 순서가 흔들리면 화면과 감사 기록이 같은 말을 하지 못한다
    return sorted(items, key=lambda item: (-item["amount_krw"], item["name"]))


def _source_account(stored: dict) -> dict:
    number = stored["primary_account_num"]
    account = next(
        (item for item in stored["accounts"] if item["account_num"] == number), None
    )
    if account is None:
        raise ValueError("프로필의 주계좌를 계좌 목록에서 찾을 수 없다")
    return account


def _occurred_at(transaction: dict) -> datetime:
    return datetime.strptime(transaction["trans_dtime"], "%Y%m%d%H%M%S")


def _format_krw(amount: int) -> str:
    if amount % 10_000 == 0:
        return f"{amount // 10_000:,}만원"
    return f"{amount:,}원"


def _mask_account_number(number: str) -> str:
    if len(number) <= 7:
        return "*" * len(number)
    return f"{number[:3]}{'*' * (len(number) - 7)}{number[-4:]}"


def build_terminate_payload(ctx: PayloadContext) -> dict:
    holder = ctx.profile["holder"]
    return {
        "applicant_name": holder["name"],
        "applicant_birth_date": holder["birth_date"],
        "applicant_contact": holder["mobile"],
        "source_account": {
            "bank": ctx.diagnosis["source_account"]["bank"],
            "account_number": ctx.profile["primary_account_num"],
        },
    }


def build_register_payload(ctx: PayloadContext) -> dict:
    """신청인 확인 항목만 싣는다.

    요청 주체(해지 기관)와 그 접수번호, 자동이체 요약은 relay 가 앞 step 의 실제 응답에서
    채운다 — 허브가 미리 적어 넣으면 중계를 증명하지 못한다.
    """
    holder = ctx.profile["holder"]
    return {
        "applicant_name": holder["name"],
        "applicant_birth_date": holder["birth_date"],
        "applicant_contact": holder["mobile"],
    }


WORKFLOW = WorkflowDef(
    id="account_transfer",
    title="자동이체 출금계좌 이동",
    trigger=detect_transferable_autopays,
    steps=(
        Step(
            id="terminate",
            capability="transfer_out_autopay",
            bind=Bind.profile_institution(),
            reason=(
                "자동이체가 등록된 출금계좌를 관리하는 은행이다 —"
                " 그 계좌의 자동이체 해지는 이 은행만 할 수 있다"
            ),
            payload=build_terminate_payload,
        ),
        Step(
            id="register",
            capability="transfer_in_autopay",
            bind=Bind.any(),
            depends_on="terminate",
            relay=Relay(
                from_step="terminate",
                institution_to="requester_institution",
                fields={
                    "receipt_number": "requester_receipt_number",
                    "autopay_summary.count": "autopay_summary.count",
                    "autopay_summary.monthly_total_krw": (
                        "autopay_summary.monthly_total_krw"
                    ),
                },
            ),
            reason=(
                "자동이체 출금계좌 등록 능력을 광고하는 인증 기관이다. 등록의 근거는"
                " 해지 은행의 접수이므로 그 접수번호와 자동이체 요약을 받아 요청한다"
            ),
            payload=build_register_payload,
        ),
    ),
)
