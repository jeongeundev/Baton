"""은행A(주거래·송금 은행) 스킬 테스트.

절차 근거는 docs/PROCESS.md A 영역. LLM 호출은 전부 mock 한다.
"""

import re
from datetime import date, datetime, time

import pytest

from server.agents import bank_a
from server.agents.common import llm

FULL_CLAIM = {
    "victim_name": "김도현",
    "victim_birth_date": "1991-04-17",
    "victim_contact": "010-2345-6789",
    "victim_address": "서울특별시 강남구 테헤란로 1",
    "damage_detail": "오늘 14:02 은행B 계좌로 4,980,000원을 이체했다",
    "claim_reason": "검찰을 사칭한 전화를 받고 이체했다",
}


def _claim_with_known_damage_transfer() -> dict:
    return {
        **FULL_CLAIM,
        "damage_transfer": {
            "occurred_at": datetime.combine(date.today(), time(14, 2))
            .astimezone()
            .isoformat(timespec="seconds"),
            "amount_krw": 4980000,
        },
    }


@pytest.fixture
def executor(monkeypatch):
    async def fake_ask_structured(*, system: str, user: str, schema: dict) -> dict:
        return {
            "suspicious": True,
            # mock 데이터에 없는 id 를 섞어 둔다 — 코드가 대조해서 버려야 한다
            "suspicious_transfer_ids": ["tr-today-01", "tr-does-not-exist"],
            "reason": "평소 이체 패턴과 금액·상대가 모두 다르다",
            "confidence": "high",
            "damage_summary": "2026-08-21 14:02 은행B 계좌로 4,980,000원 이체",
            "claim_reason_statement": "전화 금융사기로 인한 이체이므로 피해구제를 신청한다",
            # 에이전트가 무시해야 하는 필드 — 접수번호는 코드가 만든다
            "receipt_number": "LLM-이-지어낸-번호",
        }

    monkeypatch.setattr(llm, "ask_structured", fake_ask_structured)
    return bank_a.EXECUTOR_CLASS()


async def test_check_reports_unknown_account_as_data(executor):
    data = await executor.handle("check_suspicious_transfer", {"account_id": "없는계좌"})

    assert data["account_found"] is False


async def test_check_masks_account_and_returns_only_known_transfers(executor):
    data = await executor.handle("check_suspicious_transfer", {"account_id": "acct-001"})

    assert data["account_found"] is True
    assert "*" in data["account"]["masked_number"]
    assert "678901" not in data["account"]["masked_number"]

    # LLM 이 지어낸 id 는 mock 데이터에 없으므로 결과에 실리지 않는다
    ids = [transfer["id"] for transfer in data["suspicious_transfers"]]
    assert ids == ["tr-today-01"]
    assert data["suspicious"] is True
    assert data["assessment"]["reason"]


async def test_check_applies_temporary_measure_with_legal_basis(executor):
    data = await executor.handle("check_suspicious_transfer", {"account_id": "acct-001"})

    measure = data["temporary_measure"]
    assert measure["applied"] is True
    assert measure["timing"] == "지체 없이"
    assert "제2조의5" in measure["legal_basis"]


@pytest.mark.parametrize("missing", sorted(FULL_CLAIM))
async def test_claim_without_required_field_is_not_accepted(executor, missing):
    """시행령 제3조제2항이 정한 확인 항목이 빠지면 접수되지 않는다."""
    payload = {key: value for key, value in FULL_CLAIM.items() if key != missing}

    data = await executor.handle("file_relief_claim", payload)

    assert data["accepted"] is False
    assert data["missing_fields"] == [missing]
    assert "receipt_number" not in data


async def test_claim_receipt_number_is_issued_by_code(executor):
    first = await executor.handle("file_relief_claim", FULL_CLAIM)
    second = await executor.handle("file_relief_claim", FULL_CLAIM)

    assert re.fullmatch(r"BANKA-\d{8}-\d{4}", first["receipt_number"])
    assert first["receipt_number"] != second["receipt_number"]
    # LLM 이 돌려준 번호는 절대 쓰지 않는다
    assert "LLM" not in first["receipt_number"]


async def test_claim_identifies_the_fraud_account_from_transfer_time_and_amount(executor):
    data = await executor.handle("file_relief_claim", _claim_with_known_damage_transfer())

    account = data["fraud_account"]
    assert account["matched"] is True
    assert account["bank"] == "은행B"
    assert account["account_number"] == "302-9911-224466"
    assert account["holder_masked"] == "박*훈"
    assert account["occurred_at"] == _claim_with_known_damage_transfer()["damage_transfer"]["occurred_at"]
    assert account["amount_krw"] == 4980000
    assert "박지훈" not in str(account)


async def test_claim_is_accepted_without_a_matching_fraud_account(executor):
    payload = {
        **FULL_CLAIM,
        "damage_transfer": {"occurred_at": "2026-01-01T00:00:00+09:00", "amount_krw": 1},
    }

    data = await executor.handle("file_relief_claim", payload)

    assert data["accepted"] is True
    assert data["fraud_account"] == {"matched": False}


async def test_claim_is_accepted_without_damage_transfer(executor):
    data = await executor.handle("file_relief_claim", FULL_CLAIM)

    assert data["accepted"] is True
    assert data["fraud_account"] == {"matched": False}


async def test_claim_triggers_immediate_suspension_without_invented_deadline(executor):
    data = await executor.handle("file_relief_claim", FULL_CLAIM)

    suspension = data["suspension"]
    assert data["accepted"] is True
    assert suspension["applied"] is True
    assert suspension["timing"] == "즉시"
    assert suspension["scope"] == "사기이용계좌 전부"
    # 법령이 숫자 시한을 규정하지 않은 항목에 임의 일수를 붙이지 않는다 (PROCESS.md #18)
    assert suspension["legal_deadline_days"] is None


async def test_claim_written_submission_deadline_counts_from_claim_date(executor):
    """3영업일의 기산점은 지급정지일이 아니라 신청일이다 (PRD 와의 차이 #1)."""
    data = await executor.handle("file_relief_claim", FULL_CLAIM)

    submission = data["written_submission"]
    assert submission["days"] == 3
    assert submission["unit"] == "business_days"
    assert submission["basis"] == "피해구제를 신청한 날"
    assert submission["basis_date"] == data["received_at"][:10]
    assert submission["required_attachment"] == "피해자의 신분증 사본 1부"
    assert submission["grace_days"] == 14
    assert submission["grace_unit"] == "calendar_days"


async def test_claim_records_downstream_request_to_deposit_bank(executor):
    """입금은행 지급정지를 요청하는 주체는 피해자가 아니라 송금은행이다 (법 제3조제4항)."""
    data = await executor.handle("file_relief_claim", FULL_CLAIM)

    downstream = data["downstream_request"]
    assert downstream["form"] == "별지 제2호서식 지급정지요청서(금융회사용)"
    assert "제3조제4항" in downstream["legal_basis"]
    assert downstream["deadline_days"] is None  # 요청 기한 규정 없음 (PROCESS.md #24)


FULL_TRANSFER_OUT = {
    "applicant_name": "김도현",
    "applicant_birth_date": "1991-04-17",
    "applicant_contact": "010-2345-6789",
    # 허브는 마이데이터 표기(하이픈 없음)로 계좌를 넘긴다 — 대조는 은행이 한다
    "source_account": {"bank": "은행A", "account_number": "1102345678901"},
}


@pytest.mark.parametrize("missing", sorted(FULL_TRANSFER_OUT))
async def test_transfer_out_without_required_field_is_not_accepted(executor, missing):
    payload = {key: value for key, value in FULL_TRANSFER_OUT.items() if key != missing}

    data = await executor.handle("transfer_out_autopay", payload)

    assert data["accepted"] is False
    assert data["missing_fields"] == [missing]
    assert data["rejected_reason"]
    assert "receipt_number" not in data


async def test_transfer_out_rejects_an_account_that_is_not_the_applicants(executor):
    payload = dict(FULL_TRANSFER_OUT, applicant_name="박서연")

    data = await executor.handle("transfer_out_autopay", payload)

    assert data["accepted"] is False
    assert data["account_found"] is False
    assert "receipt_number" not in data


async def test_transfer_out_receipt_number_is_issued_by_code(executor):
    first = await executor.handle("transfer_out_autopay", FULL_TRANSFER_OUT)
    # 해지가 실제로 일어나므로 같은 계좌를 두 번 해지할 수 없다 — 접수번호 채번만 다시 본다
    bank_a.reset_demo_state()
    second = await executor.handle("transfer_out_autopay", FULL_TRANSFER_OUT)

    assert first["accepted"] is True
    assert re.fullmatch(r"BANKA-\d{8}-\d{4}", first["receipt_number"])
    assert first["receipt_number"] != second["receipt_number"]
    assert "LLM" not in first["receipt_number"]


async def test_transfer_out_actually_terminates_the_autopays(executor):
    """해지는 접수로 끝나지 않는다 — 이 은행이 실제로 자동이체를 지운다."""
    first = await executor.handle("transfer_out_autopay", FULL_TRANSFER_OUT)

    assert first["accepted"] is True
    assert first["autopay_summary"]["count"] == 3
    assert first["remaining_count"] == 0

    second = await executor.handle("transfer_out_autopay", FULL_TRANSFER_OUT)

    assert second["accepted"] is False
    assert second["account_found"] is True
    assert "해지할 자동이체가 없다" in second["rejected_reason"]
    assert "receipt_number" not in second


async def test_transfer_out_reports_count_and_monthly_total_with_termination_date(executor):
    data = await executor.handle("transfer_out_autopay", FULL_TRANSFER_OUT)

    summary = data["autopay_summary"]
    assert summary["count"] == 3
    assert summary["monthly_total_krw"] == 650000 + 128000 + 340000
    assert data["termination"]["scheduled_at"] > data["received_at"][:10]
    # 계좌이동에는 법정 시한이 없다 — 임의 일수를 시한처럼 붙이지 않는다
    assert data["termination"]["legal_deadline_days"] is None
    assert "데모 임의값" in data["termination"]["note"]


async def test_transfer_out_keeps_individual_autopay_detail_inside_the_bank(executor):
    """건수·합계만 나간다 — 수취인·수취계좌·납부자번호는 은행 안에 남는다 (ADR-004)."""
    data = await executor.handle("transfer_out_autopay", FULL_TRANSFER_OUT)

    rendered = str(data)
    for secret in ("행복주택관리", "통신사K", "카드사S", "999-1122-334455", "KT-88112233"):
        assert secret not in rendered
    assert "autopay" not in data or not isinstance(data.get("autopay"), list)
    assert "*" in data["source_account"]["masked_number"]
    assert "678901" not in data["source_account"]["masked_number"]
