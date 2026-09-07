import pytest
from server.orchestrator import capabilities

EXPECTED = {
 "file_relief_claim": ({"victim_name","victim_birth_date","victim_contact","victim_address","damage_detail","claim_reason","damage_transfer.occurred_at","damage_transfer.amount_krw"}, "receipt_number", "filing"),
 "suspend_fraud_account": ({"requester_institution","requester_receipt_number","target_account.bank","target_account.account_number","request_reason","victim.name","victim.birth_date","victim.contact","officer.name","officer.position","officer.contact","deposit.occurred_at","deposit.amount_krw"}, "receipt_number", "filing"),
 "draft_relief_application": ({"victim.name","victim.birth_date","victim.address","victim.phone","victim.mobile","victim.email","transfer.bank","transfer.branch","transfer.product","transfer.account_number","transfer.holder","transfer.occurred_at","transfer.amount_krw","fraud_account.bank","fraud_account.account_number","fraud_account.holder","fraud_account.deposited_at","fraud_account.amount_krw","refund_account.bank","refund_account.account_number","refund_account.holder","claim_reason"}, None, "draft_received"),
 "register_identity_theft_block": ({"name","resident_registration_number","mobile_phone","phone","address"}, "registration_number", "registration"),
 "transfer_out_autopay": ({"applicant_name","applicant_birth_date","applicant_contact","source_account.bank","source_account.account_number"}, "receipt_number", "filing"),
 "transfer_in_autopay": ({"requester_institution","requester_receipt_number","applicant_name","applicant_birth_date","applicant_contact","autopay_summary.count","autopay_summary.monthly_total_krw"}, "receipt_number", "registration"),
 "recommend_card_products": ({"goal","constraints.annual_fee_max_krw","constraints.benefit_focus","constraints.card_type"}, None, "advice"),
 "recommend_loan_products": ({"goal","constraints.amount_krw","constraints.loan_purpose","constraints.repayment_years"}, None, "advice"),
 "recommend_deposit_products": ({"goal","constraints.amount_krw","constraints.term_months","constraints.product_type"}, None, "advice"),
}

# 기관의 상태를 바꾸지 않는 상담형 capability — 위임장 없이 수행되는 유일한 부류다
CONSULT_ONLY = {
    "recommend_card_products",
    "recommend_loan_products",
    "recommend_deposit_products",
}

def test_capability_contract_is_fixed_explicitly():
    assert set(capabilities.CAPABILITIES) == set(EXPECTED)
    for capability_id, (fields, receipt, result_type) in EXPECTED.items():
        item = capabilities.get(capability_id)
        assert item.fields_vocab == frozenset(fields)
        assert item.receipt_key == receipt
        assert item.result_type == result_type

def test_get_rejects_unknown_capability():
    with pytest.raises(capabilities.UnknownCapability): capabilities.get("unknown")

def test_is_known_and_vocab_checks():
    assert capabilities.is_known("file_relief_claim") and not capabilities.is_known("unknown")
    assert capabilities.in_vocab("file_relief_claim", ["victim_name", "secret"]) == {"secret"}

def test_fields_are_nonempty_paths_without_whitespace():
    assert all(path and not any(c.isspace() for c in path) for item in capabilities.CAPABILITIES.values() for path in item.fields_vocab)


def test_consult_capabilities_declare_that_they_do_not_execute():
    """can_execute 는 상담과 실행을 가르는 축이다 — 상담형에 실행을 요구하는 경로를 막는다."""
    for capability_id, item in capabilities.CAPABILITIES.items():
        assert item.can_execute is (capability_id not in CONSULT_ONLY), capability_id
