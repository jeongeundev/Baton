"""명의보호(credit-guard) 스킬 테스트.

증명 대상은 둘이다. (1) 이 에이전트는 LLM 없이 규칙만으로 동작한다 (ADR-008).
(2) 정형을 벗어난 질의는 추측 없이 사유와 함께 거절된다.
절차 근거는 docs/PROCESS.md D 영역.
"""

import re
import subprocess
import sys
from datetime import time
from pathlib import Path

import pytest

from server.agents import credit_guard
from server.agents.common.executor import NeedsInput, SkillPayloadError

REPO_ROOT = Path(__file__).resolve().parents[2]

SKILL = "register_identity_theft_block"

ADDRESS = "서울특별시 중구 세종대로 110"
FULL_REQUEST = {
    "name": "김도현",
    "resident_registration_number": "910417-1234567",
    "mobile_phone": "010-2345-6789",
    "phone": "02-3456-7890",
    "address": ADDRESS,
}


@pytest.fixture
def executor():
    return credit_guard.EXECUTOR_CLASS()


async def test_structured_request_is_registered(executor):
    data = await executor.handle(SKILL, {**FULL_REQUEST, "address": ADDRESS})

    assert data["registered"] is True
    assert data["exposure_registration"]["operator"] == "금융감독원"
    assert data["msafer"]["operator"] == "한국정보통신진흥협회(KAIT)"


async def test_address_is_requested_for_registered_mail(executor):
    result = await executor.handle(
        SKILL, {key: value for key, value in FULL_REQUEST.items() if key != "address"}
    )

    assert isinstance(result, NeedsInput)
    assert result.fields == ("address",)
    assert "등기" in result.purpose


async def test_resume_merges_prior_and_masks_notification_address(executor):
    prior = {key: value for key, value in FULL_REQUEST.items() if key != "address"}
    data = await executor.handle(SKILL, {"address": ADDRESS}, prior=prior)

    assert data["notification"]["method"] == "등기우편"
    assert data["notification"]["address_masked"] != ADDRESS
    assert ADDRESS not in str(data)


async def test_missing_field_is_refused_with_the_field_and_the_reason(executor):
    payload = {key: value for key, value in FULL_REQUEST.items() if key != "phone"}

    with pytest.raises(SkillPayloadError) as exc_info:
        await executor.handle(SKILL, payload)

    message = str(exc_info.value)
    assert "phone" in message
    assert "빠졌다" in message


async def test_malformed_field_is_not_guessed(executor):
    payload = dict(FULL_REQUEST, resident_registration_number="9104171234567")

    with pytest.raises(SkillPayloadError) as exc_info:
        await executor.handle(SKILL, payload)

    message = str(exc_info.value)
    assert "resident_registration_number" in message
    assert "형식" in message


async def test_registration_number_is_issued_by_code(executor):
    first = await executor.handle(SKILL, FULL_REQUEST)
    second = await executor.handle(SKILL, FULL_REQUEST)

    assert re.fullmatch(r"CGUARD-\d{8}-\d{4}", first["registration_number"])
    assert first["registration_number"] != second["registration_number"]


async def test_expiry_is_not_invented(executor):
    """등록 유효기간은 1차 자료에서 확인되지 않았다 (PROCESS.md 미확인 #20)."""
    data = await executor.handle(SKILL, FULL_REQUEST)

    exposure = data["exposure_registration"]
    assert exposure["expires_at"] is None
    assert "미확인" in exposure["expiry_note"]
    assert exposure["personal_data_retention"]["years"] == 1
    assert exposure["personal_data_retention"]["basis"] == "등록해제일"


async def test_propagation_gap_is_disclosed(executor):
    """전파되지 않는 기관이 있다는 사실을 빼면 정직한 mock 이 아니다 (PROCESS.md D-2)."""
    data = await executor.handle(SKILL, FULL_REQUEST)

    propagation = data["exposure_registration"]["propagation"]
    assert propagation["min_seconds"] == 30
    assert propagation["max_seconds"] == 3600
    assert "전파되지 않" in propagation["note"]


def test_msafer_block_window_follows_service_hours():
    """가입제한은 09:00~22:00 에만 이용할 수 있다 (msafer.or.kr FAQ)."""
    assert credit_guard.is_block_service_open(time(8, 59)) is False
    assert credit_guard.is_block_service_open(time(9, 0)) is True
    assert credit_guard.is_block_service_open(time(21, 59)) is True
    assert credit_guard.is_block_service_open(time(22, 0)) is False


async def test_msafer_block_reports_service_window(executor):
    data = await executor.handle(SKILL, FULL_REQUEST)

    block = data["msafer"]["subscription_block"]
    assert block["service_hours"] == "09:00~22:00"
    assert isinstance(block["available_now"], bool)
    assert block["applied"] is block["available_now"]
    assert data["msafer"]["subscription_status_inquiry"]["available_hours"] == "24시간"


async def test_identifiers_are_masked(executor):
    data = await executor.handle(SKILL, FULL_REQUEST)

    applicant = data["applicant"]
    assert applicant["name_masked"] != FULL_REQUEST["name"]
    assert applicant["resident_registration_number_masked"].endswith("******")
    assert "1234567" not in applicant["resident_registration_number_masked"]
    assert "2345" not in applicant["mobile_phone_masked"]


def test_institution_is_the_two_real_windows_not_a_credit_bureau():
    """PRD 의 '신용정보원'은 사실 오류다 (PROCESS.md 「PRD와의 차이」 #4)."""
    text = f"{credit_guard.NAME} {credit_guard.DESCRIPTION}"

    assert "신용정보원" not in text
    assert "금융감독원" in text
    assert "KAIT" in text or "한국정보통신진흥협회" in text


def test_agent_does_not_depend_on_anthropic():
    """규칙 기반임이 import 그래프로 증명된다 (ADR-008)."""
    probe = (
        "import sys; import server.agents.credit_guard; "
        "sys.exit(1 if 'anthropic' in sys.modules else 0)"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe], cwd=REPO_ROOT, capture_output=True, text=True
    )

    assert result.returncode == 0, result.stderr
