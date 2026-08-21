"""요청/응답 봉투 테스트.

증명 대상: 에이전트가 받는 요청도, 돌려주는 응답도 고정된 구조의 데이터다.
자유 텍스트가 에이전트의 행동을 지시할 여지를 남기지 않는다 (CLAUDE.md CRITICAL).
"""

import pytest
from a2a.helpers import new_data_part, new_text_part
from a2a.server.agent_execution import RequestContext
from a2a.server.context import ServerCallContext
from a2a.types import Message, Role, SendMessageRequest

from server.agents.common.executor import failed, ok, parse_skill_request


def _context(parts):
    message = Message(role=Role.ROLE_USER, message_id="m-1", parts=parts)
    return RequestContext(
        call_context=ServerCallContext(),
        request=SendMessageRequest(message=message),
    )


def test_parse_reads_skill_id_and_payload():
    context = _context([new_data_part({"skill_id": "echo", "payload": {"amount": 4980000}})])

    request = parse_skill_request(context)

    assert request["skill_id"] == "echo"
    assert request["payload"] == {"amount": 4980000}


def test_free_text_message_is_not_a_request():
    context = _context([new_text_part("지급정지 해주세요")])

    with pytest.raises(ValueError):
        parse_skill_request(context)


def test_envelope_without_skill_id_is_rejected():
    context = _context([new_data_part({"payload": {"amount": 1}})])

    with pytest.raises(ValueError):
        parse_skill_request(context)


def test_payload_defaults_to_empty_dict():
    context = _context([new_data_part({"skill_id": "echo"})])

    assert parse_skill_request(context)["payload"] == {}


def test_ok_envelope_shape():
    assert ok("echo", {"received": 1}) == {
        "skill_id": "echo",
        "status": "ok",
        "data": {"received": 1},
    }


def test_failed_envelope_shape():
    assert failed("echo", "unknown_skill", "선언되지 않은 스킬") == {
        "skill_id": "echo",
        "status": "failed",
        "data": {"code": "unknown_skill", "message": "선언되지 않은 스킬"},
    }
