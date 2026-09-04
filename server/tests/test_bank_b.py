"""은행B(입금·사기이용계좌 은행) 스킬 테스트.

절차 근거는 docs/PROCESS.md B 영역. LLM 호출은 전부 mock 한다.
"""

import re

import pytest

from server.agents import bank_b
from server.agents.common import llm

FULL_REQUEST = {
    "requester_institution": "은행A",
    "requester_receipt_number": "BANKA-20260821-0001",
    "target_account": {"bank": "은행B", "account_number": "302-9911-224466", "holder": "박지훈"},
    "request_reason": "전기통신금융사기 피해금이 입금된 계좌다",
    "victim": {"name": "김도현", "birth_date": "1991-04-17", "contact": "010-2345-6789"},
    "officer": {"name": "이수민", "position": "과장", "contact": "02-1234-5678"},
    "deposit": {"occurred_at": "2026-08-21T14:02:00+09:00", "amount_krw": 4980000},
}


@pytest.fixture
def executor(monkeypatch):
    async def fake_ask_structured(*, system: str, user: str, schema: dict) -> dict:
        return {
            "rationale": "개설 10일 이내 신규계좌에 당일 다수 입금이 집중되었다",
            "receipt_number": "LLM-이-지어낸-번호",
        }

    monkeypatch.setattr(llm, "ask_structured", fake_ask_structured)
    return bank_b.EXECUTOR_CLASS()


async def test_request_from_victim_directly_is_rejected(executor):
    """지급정지를 요청하는 주체는 피해자가 아니라 송금은행이다 (법 제3조제4항)."""
    payload = {key: value for key, value in FULL_REQUEST.items() if key != "requester_institution"}

    data = await executor.handle("suspend_fraud_account", payload)

    assert data["accepted"] is False
    assert "requester_institution" in data["missing_fields"]
    assert "제3조제4항" in data["rejected_reason"]


async def test_unknown_account_is_not_suspended(executor):
    payload = dict(FULL_REQUEST, target_account={"account_number": "999-0000-000000"})

    data = await executor.handle("suspend_fraud_account", payload)

    assert data["account_found"] is False
    assert data["suspension"]["applied"] is False


async def test_suspension_is_immediate_and_covers_whole_account(executor):
    data = await executor.handle("suspend_fraud_account", FULL_REQUEST)

    suspension = data["suspension"]
    assert data["accepted"] is True
    assert suspension["applied"] is True
    assert suspension["timing"] == "즉시"
    assert suspension["scope"] == "사기이용계좌 전부"
    assert suspension["legal_deadline_days"] is None  # 법령은 "즉시"만 규정 (PROCESS.md #18)
    assert suspension["ledger_recorded"] is True


async def test_receipt_number_is_issued_by_code(executor):
    first = await executor.handle("suspend_fraud_account", FULL_REQUEST)
    second = await executor.handle("suspend_fraud_account", FULL_REQUEST)

    assert re.fullmatch(r"BANKB-\d{8}-\d{4}", first["receipt_number"])
    assert first["receipt_number"] != second["receipt_number"]
    assert "LLM" not in first["receipt_number"]


async def test_grounds_are_matched_by_code_and_narrated_by_llm(executor):
    data = await executor.handle("suspend_fraud_account", FULL_REQUEST)

    grounds = data["grounds"]
    assert grounds["recognized"] is True
    assert grounds["indicators"]  # mock 데이터에서 온 사정 — LLM 이 만들지 않는다
    assert grounds["rationale"]  # 서술만 LLM
    assert "제4조제1항" in grounds["legal_basis"]


async def test_notification_targets_follow_the_statute(executor):
    data = await executor.handle("suspend_fraud_account", FULL_REQUEST)

    notifications = data["notifications"]
    assert notifications["timing"] == "지체 없이"
    assert len(notifications["targets"]) == 6  # 법 제4조제2항 각 호
    labels = " ".join(target["target"] for target in notifications["targets"])
    assert "명의인" in labels and "금융감독원" in labels
    assert notifications["public_notice_when_unreachable"]["min_days"] == 14


async def test_pending_form_fields_carry_three_business_day_deadline(executor):
    payload = {key: value for key, value in FULL_REQUEST.items() if key not in ("victim", "officer")}

    data = await executor.handle("suspend_fraud_account", payload)

    assert data["accepted"] is True  # 긴급 시 시스템 선요청 (시행령 제4조제2항)
    assert set(data["pending_form_fields"]) == {"victim", "officer"}
    submission = data["document_submission"]
    assert submission["days"] == 3
    assert submission["unit"] == "business_days"
    assert submission["basis"] == "지급정지를 요청한 날"


async def test_claim_extinction_publication_is_requested(executor):
    data = await executor.handle("suspend_fraud_account", FULL_REQUEST)

    request = data["claim_extinction_request"]
    assert request["requested"] is True
    assert request["to"] == "금융감독원"
    assert request["timing"] == "지체 없이"
    assert "제5조제1항" in request["legal_basis"]


async def test_account_holder_is_masked(executor):
    data = await executor.handle("suspend_fraud_account", FULL_REQUEST)

    assert "*" in data["account"]["masked_number"]
    assert "224466" not in data["account"]["masked_number"]
    assert data["account"]["holder_masked"] != "박지훈"


FULL_TRANSFER_IN = {
    "requester_institution": "은행A",
    "requester_receipt_number": "BANKA-20260902-0001",
    "applicant_name": "김도현",
    "applicant_birth_date": "1991-04-17",
    "applicant_contact": "010-2345-6789",
    # 목록이 아니라 스칼라 요약만 온다 — 개별 자동이체는 해지 은행 안에 남는다 (ADR-004)
    "autopay_summary": {"count": 3, "monthly_total_krw": 1118000},
}


@pytest.mark.parametrize("missing", sorted(FULL_TRANSFER_IN))
async def test_transfer_in_without_required_field_is_not_accepted(executor, missing):
    payload = {key: value for key, value in FULL_TRANSFER_IN.items() if key != missing}

    data = await executor.handle("transfer_in_autopay", payload)

    assert data["accepted"] is False
    assert data["missing_fields"] == [missing]
    assert data["rejected_reason"]
    assert "receipt_number" not in data


async def test_transfer_in_is_rejected_when_the_applicant_is_not_a_customer(executor):
    """등록할 계좌는 허브가 지정하지 않는다 — 이 은행이 자기 고객에서 찾는다."""
    payload = dict(FULL_TRANSFER_IN, applicant_name="박서연")

    data = await executor.handle("transfer_in_autopay", payload)

    assert data["accepted"] is False
    assert data["account_found"] is False
    assert data["rejected_reason"]
    assert "receipt_number" not in data


async def test_transfer_in_receipt_number_is_issued_by_code(executor):
    first = await executor.handle("transfer_in_autopay", FULL_TRANSFER_IN)
    second = await executor.handle("transfer_in_autopay", FULL_TRANSFER_IN)

    assert first["accepted"] is True
    assert re.fullmatch(r"BANKB-\d{8}-\d{4}", first["receipt_number"])
    assert first["receipt_number"] != second["receipt_number"]
    assert "LLM" not in first["receipt_number"]


async def test_transfer_in_registers_on_the_applicants_own_account(executor):
    data = await executor.handle("transfer_in_autopay", FULL_TRANSFER_IN)

    assert data["account_found"] is True
    assert "*" in data["account"]["masked_number"]
    assert "880033" not in data["account"]["masked_number"]
    assert data["account"]["holder_masked"] != "김도현"
    assert data["registered_count"] == 3
    assert data["monthly_total_krw"] == 1118000
    assert data["effective_from"] > data["received_at"][:10]


async def test_transfer_in_records_the_requesting_bank_and_its_receipt(executor):
    """등록은 해지 은행의 접수를 근거로 이루어진다 — 그 사실이 응답에 남아야 한다."""
    data = await executor.handle("transfer_in_autopay", FULL_TRANSFER_IN)

    assert data["requester"]["institution"] == "은행A"
    assert data["requester"]["receipt_number"] == "BANKA-20260902-0001"


async def test_transfer_in_actually_registers_the_autopays(executor):
    """등록은 접수로 끝나지 않는다 — 이 은행이 실제로 자동이체를 넘겨받아 보유한다."""
    first = await executor.handle("transfer_in_autopay", FULL_TRANSFER_IN)

    assert first["accepted"] is True
    assert first["registered_count"] == 3
    assert first["autopay_total"] == 1

    second = await executor.handle("transfer_in_autopay", FULL_TRANSFER_IN)

    # 같은 신청인의 두 번째 이동도 접수된다 — 다른 은행에서 또 옮겨올 수 있기 때문이다
    assert second["accepted"] is True
    assert second["autopay_total"] == 2
