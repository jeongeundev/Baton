"""Baton이 공개 규격으로 관리하는 capability 어휘."""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Capability:
    id: str
    name: str
    fields_vocab: frozenset[str]
    receipt_key: str | None
    result_type: str
    # 위임이 끝난 뒤 화면에 남길 (응답 키, 라벨). 접수번호가 "요청했다"의 증거라면 이쪽은
    # "실제로 바뀌었다"의 증거다 — 기관이 응답에 담아 준 값만 쓴다.
    outcome: tuple[tuple[str, str], ...] = ()
    # 이 capability 가 기관의 상태를 바꾸는가. 거짓이면 상담·조회로 끝나는 능력이고,
    # 위임장(mandate) 없이 수행된다 — 실행 권한이 없는 서비스에 실행을 요구하지 않는다.
    can_execute: bool = True


class UnknownCapability(Exception):
    """capability 어휘에 없는 id. code: unknown_capability"""

    code = "unknown_capability"

    def __init__(self, capability_id: str) -> None:
        super().__init__(f"알 수 없는 capability다: {capability_id}")


CAPABILITIES: dict[str, Capability] = {
    "file_relief_claim": Capability(
        id="file_relief_claim",
        name="피해구제 신청 접수",
        fields_vocab=frozenset(
            {
                "victim_name",
                "victim_birth_date",
                "victim_contact",
                "victim_address",
                "damage_detail",
                "claim_reason",
                "damage_transfer.occurred_at",
                "damage_transfer.amount_krw",
            }
        ),
        receipt_key="receipt_number",
        result_type="filing",
    ),
    "suspend_fraud_account": Capability(
        id="suspend_fraud_account",
        name="사기계좌 지급정지 요청",
        fields_vocab=frozenset(
            {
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
            }
        ),
        receipt_key="receipt_number",
        result_type="filing",
    ),
    "draft_relief_application": Capability(
        id="draft_relief_application",
        name="피해구제 신청 초안 작성",
        fields_vocab=frozenset(
            {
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
            }
        ),
        receipt_key=None,
        result_type="draft_received",
    ),
    "transfer_out_autopay": Capability(
        id="transfer_out_autopay",
        name="자동이체 출금계좌 해지",
        fields_vocab=frozenset(
            {
                "applicant_name",
                "applicant_birth_date",
                "applicant_contact",
                "source_account.bank",
                "source_account.account_number",
            }
        ),
        receipt_key="receipt_number",
        result_type="filing",
        outcome=(("remaining_count", "해지 후 이 계좌에 남은 자동이체"),),
    ),
    "transfer_in_autopay": Capability(
        id="transfer_in_autopay",
        name="자동이체 출금계좌 등록",
        # 자동이체 목록 자체는 어휘에 없다 — 건수·월 합계 스칼라만 오간다 (ADR-004, minimize 의 컨테이너 차단)
        fields_vocab=frozenset(
            {
                "requester_institution",
                "requester_receipt_number",
                "applicant_name",
                "applicant_birth_date",
                "applicant_contact",
                "autopay_summary.count",
                "autopay_summary.monthly_total_krw",
            }
        ),
        receipt_key="receipt_number",
        result_type="registration",
        outcome=(
            ("registered_count", "넘겨받아 등록한 자동이체"),
            ("autopay_total", "이 은행이 보유하게 된 자동이체"),
        ),
    ),
    "recommend_card_products": Capability(
        id="recommend_card_products",
        name="카드 상품 상담·추천",
        # 상담에 오가는 것은 사용자가 스스로 말한 목적과 조건뿐이다. 마이데이터에서 받은
        # 계좌·거래는 이 어휘에 없으므로 상담 AI 에게는 어떤 경로로도 나가지 않는다.
        fields_vocab=frozenset(
            {
                "goal",
                "constraints.annual_fee_max_krw",
                "constraints.benefit_focus",
                "constraints.card_type",
            }
        ),
        receipt_key=None,
        result_type="advice",
        can_execute=False,
    ),
    "recommend_loan_products": Capability(
        id="recommend_loan_products",
        name="대출 상품 상담·추천",
        fields_vocab=frozenset(
            {
                "goal",
                "constraints.amount_krw",
                "constraints.loan_purpose",
                "constraints.repayment_years",
            }
        ),
        receipt_key=None,
        result_type="advice",
        can_execute=False,
    ),
    "recommend_deposit_products": Capability(
        id="recommend_deposit_products",
        name="예·적금 상품 상담·추천",
        fields_vocab=frozenset(
            {
                "goal",
                "constraints.amount_krw",
                "constraints.term_months",
                "constraints.product_type",
            }
        ),
        receipt_key=None,
        result_type="advice",
        can_execute=False,
    ),
    "register_identity_theft_block": Capability(
        id="register_identity_theft_block",
        name="명의도용 차단 등록",
        fields_vocab=frozenset(
            {
                "name",
                "resident_registration_number",
                "mobile_phone",
                "phone",
                "address",
            }
        ),
        receipt_key="registration_number",
        result_type="registration",
    ),
}


def get(capability_id: str) -> Capability:
    try:
        return CAPABILITIES[capability_id]
    except KeyError as error:
        raise UnknownCapability(capability_id) from error


def is_known(capability_id: str) -> bool:
    return capability_id in CAPABILITIES


def in_vocab(capability_id: str, fields: Iterable[str]) -> frozenset[str]:
    return frozenset(fields) - get(capability_id).fields_vocab
