"""금융감독원 피해구제 에이전트 스킬 테스트.

절차 근거는 docs/PROCESS.md C 영역. LLM 호출은 전부 mock 한다.
가장 중요한 경계: 금감원은 피해구제 신청을 접수하지 않는다 (PRD 와의 차이 #3).
"""

import pytest

from server.agents import fss_relief
from server.agents.common import llm

APPLICATION = {
    "victim": {
        "name": "김도현",
        "birth_date": "1991-04-17",
        "address": "서울특별시 강남구 테헤란로 1",
        "phone": "02-555-0100",
        "mobile": "010-2345-6789",
        "email": "dohyun@example.com",
    },
    "transfer": {
        "bank": "은행A",
        "branch": "역삼지점",
        "product": "저축예금",
        "account_number": "110-2345-678901",
        "holder": "김도현",
        "occurred_at": "2026-08-21T14:02:00+09:00",
        "amount_krw": 4980000,
    },
    "fraud_account": {
        "bank": "은행B",
        "account_number": "302-9911-224466",
        "holder": "박지훈",
        "deposited_at": "2026-08-21T14:02:00+09:00",
        "amount_krw": 4980000,
    },
    "refund_account": {"bank": "은행A", "account_number": "110-2345-678901", "holder": "김도현"},
    "claim_reason": "검찰을 사칭한 전화를 받고 이체했다",
}


@pytest.fixture
def executor(monkeypatch):
    async def fake_ask_structured(*, system: str, user: str, schema: dict) -> dict:
        return {
            "claim_reason_statement": "검찰 사칭 전화에 속아 4,980,000원을 이체했으므로 피해구제를 신청한다",
            "summary": "서면 신청서류 제출 기한이 가장 먼저 도래한다",
            "receipt_number": "LLM-이-지어낸-번호",
        }

    monkeypatch.setattr(llm, "ask_structured", fake_ask_structured)
    return fss_relief.EXECUTOR_CLASS()


async def test_draft_is_not_a_receipt(executor):
    """초안 작성일 뿐 접수가 아니다 — 접수번호를 만들지 않는다."""
    data = await executor.handle("draft_relief_application", APPLICATION)

    assert "receipt_number" not in data
    assert "accepted" not in data


async def test_draft_routes_submission_to_the_financial_company(executor):
    data = await executor.handle("draft_relief_application", APPLICATION)

    submit_to = data["submit_to"]
    assert submit_to["institution_type"] == "피해금을 송금·이체한 계좌를 관리하는 금융회사"
    assert "제3조제1항" in submit_to["legal_basis"]
    assert submit_to["fss_receives_application"] is False
    assert len(submit_to["fss_role"]) == 3  # 개시공고·채권소멸 통지·환급금 결정


async def test_draft_fills_form_sections_and_reports_gaps(executor):
    payload = {key: value for key, value in APPLICATION.items() if key != "refund_account"}

    data = await executor.handle("draft_relief_application", payload)

    assert data["form"]["name"] == "피해구제신청서"
    assert "별지 제1호서식" in data["form"]["legal_basis"]
    assert data["draft"]["victim"]["name"] == "김도현"
    assert data["draft"]["claim_reason"]  # LLM 이 정돈한 신청사유 문장
    assert data["missing_fields"] == ["refund_account"]


async def test_draft_states_required_attachment_and_penalty(executor):
    data = await executor.handle("draft_relief_application", APPLICATION)

    assert data["required_attachments"] == ["피해자의 신분증 사본 1부"]
    assert "제16조제1호" in data["false_claim_warning"]


async def test_draft_written_submission_deadline(executor):
    data = await executor.handle("draft_relief_application", APPLICATION)

    submission = data["written_submission"]
    assert submission["days"] == 3
    assert submission["unit"] == "business_days"
    assert submission["basis"] == "피해구제를 신청한 날"


async def test_deadlines_cover_the_statutory_timeline(executor):
    data = await executor.handle("explain_deadlines", {})

    by_id = {item["id"]: item for item in data["deadlines"]}
    assert {"T1", "T2", "T6", "T7", "T8", "T9", "T10", "T11"} <= set(by_id)

    assert by_id["T1"]["value"] == 3
    assert by_id["T1"]["unit"] == "business_days"
    assert by_id["T1"]["basis"] == "피해구제를 신청한 날"

    assert by_id["T9"]["value"] == 2
    assert by_id["T9"]["unit"] == "months"
    assert by_id["T9"]["basis"] == "최초 개시공고일"

    assert by_id["T10"]["value"] == 14
    assert by_id["T10"]["unit"] == "calendar_days"
    assert by_id["T10"]["basis"] == "채권이 소멸된 날"


async def test_deadlines_never_invent_numbers_for_immediate_duties(executor):
    """'즉시'·'지체 없이' 로만 규정된 항목에 임의 일수를 붙이지 않는다."""
    data = await executor.handle("explain_deadlines", {})

    assert data["no_numeric_deadline"]
    for item in data["no_numeric_deadline"]:
        assert item["timing"] in {"즉시", "지체 없이"}
        assert "value" not in item
        assert item["legal_basis"]

    assert data["summary"]  # 요약 문장만 LLM
