"""요청/응답 봉투 테스트.

증명 대상: 에이전트가 받는 요청도, 돌려주는 응답도 고정된 구조의 데이터다.
자유 텍스트가 에이전트의 행동을 지시할 여지를 남기지 않는다 (CLAUDE.md CRITICAL).
"""

import httpx
import pytest
from a2a.client import A2ACardResolver, ClientConfig, ClientFactory
from a2a.helpers import get_data_parts, new_data_part, new_text_part
from a2a.server.agent_execution import RequestContext
from a2a.server.context import ServerCallContext
from a2a.types import Message, Role, SendMessageRequest, TaskState

from server.agents.common.executor import failed, ok, parse_skill_request
from server.tests.dummy_agent import DUMMY_BASE_URL, DUMMY_MOUNT_PATH, build_dummy_agent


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


@pytest.fixture
async def dummy_client():
    app, _ = build_dummy_agent()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=DUMMY_BASE_URL
    ) as client:
        yield client


async def _send(client, skill_id: str, payload: dict, *, task_id=None, context_id=None):
    card = await A2ACardResolver(client, f"{DUMMY_BASE_URL}{DUMMY_MOUNT_PATH}").get_agent_card()
    a2a = ClientFactory(ClientConfig(httpx_client=client, streaming=False)).create(card)
    message = Message(
        role=Role.ROLE_USER,
        message_id=f"message-{skill_id}",
        task_id=task_id,
        context_id=context_id,
        parts=[new_data_part({"skill_id": skill_id, "payload": payload})],
    )
    events = [event async for event in a2a.send_message(SendMessageRequest(message=message))]
    return next(event.task for event in reversed(events) if event.WhichOneof("payload") == "task")


def _artifact_envelope(task):
    return get_data_parts(task.artifacts[0].parts)[0]


async def test_echo_completes_with_result_artifact(dummy_client):
    task = await _send(dummy_client, "echo", {"amount": 4980000})

    assert task.status.state == TaskState.TASK_STATE_COMPLETED
    assert _artifact_envelope(task) == {
        "skill_id": "echo",
        "status": "ok",
        "data": {"echo": {"amount": 4980000}},
    }


@pytest.mark.parametrize(
    ("skill_id", "payload", "code", "message"),
    [
        ("picky", {}, "invalid_payload", "amount: 필수 항목이 빠졌다"),
        ("missing", {}, "unknown_skill", "이 에이전트가 선언하지 않은 스킬이다"),
    ],
)
async def test_expected_failures_use_failed_artifacts(
    dummy_client, skill_id, payload, code, message
):
    task = await _send(dummy_client, skill_id, payload)

    envelope = _artifact_envelope(task)
    assert task.status.state == TaskState.TASK_STATE_FAILED
    assert envelope["skill_id"] == skill_id
    assert envelope["status"] == "failed"
    assert envelope["data"] == {"code": code, "message": message}


async def test_handler_error_hides_internal_exception(dummy_client):
    task = await _send(dummy_client, "boom", {})

    envelope = _artifact_envelope(task)
    assert task.status.state == TaskState.TASK_STATE_FAILED
    assert envelope["skill_id"] == "boom"
    assert envelope["status"] == "failed"
    assert envelope["data"]["code"] == "handler_error"
    assert "의도된 실패" not in str(envelope)


async def test_free_text_fails_as_invalid_request_artifact(dummy_client):
    card = await A2ACardResolver(
        dummy_client, f"{DUMMY_BASE_URL}{DUMMY_MOUNT_PATH}"
    ).get_agent_card()
    a2a = ClientFactory(ClientConfig(httpx_client=dummy_client, streaming=False)).create(card)
    message = Message(
        role=Role.ROLE_USER,
        message_id="free-text",
        parts=[new_text_part("지급정지 해주세요")],
    )

    events = [event async for event in a2a.send_message(SendMessageRequest(message=message))]
    task = next(event.task for event in reversed(events) if event.WhichOneof("payload") == "task")

    assert task.status.state == TaskState.TASK_STATE_FAILED
    assert _artifact_envelope(task)["data"]["code"] == "invalid_request"


async def test_needy_task_can_resume_with_prior_payload(dummy_client):
    interrupted = await _send(dummy_client, "needy", {"original": "값"})

    assert interrupted.status.state == TaskState.TASK_STATE_INPUT_REQUIRED
    assert list(interrupted.artifacts) == []
    assert get_data_parts(interrupted.status.message.parts)[0] == {
        "needs": {"fields": ["extra"], "purpose": "추가 확인이 필요하다"}
    }

    completed = await _send(
        dummy_client,
        "needy",
        {"extra": "값"},
        task_id=interrupted.id,
        context_id=interrupted.context_id,
    )

    assert completed.status.state == TaskState.TASK_STATE_COMPLETED
    assert _artifact_envelope(completed)["data"]["echo"] == {
        "original": "값",
        "extra": "값",
    }
