"""요청/응답 봉투 + 모든 Baton 에이전트의 Executor 베이스.

A2A 메시지를 자유 텍스트가 아니라 고정된 구조의 데이터로만 주고받는다.
구조가 고정되어 있어야 오케스트레이터가 응답 텍스트를 지시로 해석할 여지가 사라진다.
"""

import logging
from dataclasses import dataclass
from typing import TypedDict

from a2a.helpers import get_data_parts, new_data_message, new_data_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.tasks import TaskUpdater
from a2a.types import Task, TaskStatus
from a2a.utils.errors import UnsupportedOperationError

from server.agents.common.card import JSON_MODE

logger = logging.getLogger(__name__)


class SkillRequest(TypedDict):
    skill_id: str
    payload: dict


class SkillPayloadError(Exception):
    """payload 가 스킬이 요구하는 정형을 벗어났다.

    핸들러가 부족한 값을 추측해 처리하는 대신 던진다 — 사유는 그대로 응답 봉투에 실린다.
    내부 오류(handler_error)와 달리 호출자가 고칠 수 있는 실패이므로 메시지를 감추지 않는다.
    """

    code = "invalid_payload"


@dataclass(frozen=True)
class NeedsInput:
    """이 요청을 끝내려면 추가 필드가 필요하다."""

    fields: tuple[str, ...]
    purpose: str


def parse_skill_request(context: RequestContext) -> SkillRequest:
    """A2A 메시지에서 정형 요청 봉투를 꺼낸다.

    Raises:
        ValueError: 봉투가 없거나 형식이 어긋날 때. 자유 텍스트 메시지는 요청이 아니다.
    """
    message = context.message
    data_parts = get_data_parts(list(message.parts)) if message else []
    if not data_parts:
        raise ValueError("정형 요청 봉투(data part)가 없다")

    envelope = data_parts[0]
    if not isinstance(envelope, dict):
        raise ValueError("요청 봉투는 객체여야 한다")

    skill_id = envelope.get("skill_id")
    if not isinstance(skill_id, str) or not skill_id:
        raise ValueError("요청 봉투에 skill_id 가 없다")

    payload = envelope.get("payload") or {}
    if not isinstance(payload, dict):
        raise ValueError("payload 는 객체여야 한다")

    return SkillRequest(skill_id=skill_id, payload=payload)


def ok(skill_id: str, data: dict) -> dict:
    return {"skill_id": skill_id, "status": "ok", "data": data}


def failed(skill_id: str, code: str, message: str) -> dict:
    return {
        "skill_id": skill_id,
        "status": "failed",
        "data": {"code": code, "message": message},
    }


class BatonAgentExecutor(AgentExecutor):
    """모든 Baton 에이전트의 베이스. 하위 클래스는 handle() 만 구현한다."""

    skill_ids: frozenset[str] = frozenset()

    async def handle(
        self, skill_id: str, payload: dict, prior: dict | None = None
    ) -> dict | NeedsInput:
        raise NotImplementedError

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        prior = None
        if context.current_task is None:
            await event_queue.enqueue_event(
                Task(
                    id=context.task_id,
                    context_id=context.context_id,
                    status=TaskStatus(),
                    history=[context.message] if context.message else [],
                )
            )
            await updater.submit()
        else:
            prior = _prior_payload(context)
        await updater.start_work()

        try:
            request = parse_skill_request(context)
        except ValueError as exc:
            await self._fail(updater, failed("", "invalid_request", str(exc)))
            return

        skill_id = request["skill_id"]
        if skill_id not in self.skill_ids:
            await self._fail(
                updater,
                failed(skill_id, "unknown_skill", "이 에이전트가 선언하지 않은 스킬이다"),
            )
            return

        try:
            result = await self.handle(skill_id, request["payload"], prior)
        except SkillPayloadError as exc:
            await self._fail(updater, failed(skill_id, SkillPayloadError.code, str(exc)))
            return
        except Exception:
            logger.exception("스킬 처리 실패: %s", skill_id)
            await self._fail(
                updater,
                failed(skill_id, "handler_error", "에이전트 처리 중 오류가 발생했다"),
            )
            return

        if isinstance(result, NeedsInput):
            await updater.requires_input(
                new_data_message(
                    {"needs": {"fields": list(result.fields), "purpose": result.purpose}},
                    media_type=JSON_MODE,
                    context_id=context.context_id,
                    task_id=context.task_id,
                )
            )
            return

        await updater.add_artifact(
            [new_data_part(ok(skill_id, result), media_type=JSON_MODE)], name=skill_id
        )
        await updater.complete()

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise UnsupportedOperationError("Baton 에이전트는 취소를 지원하지 않는다")

    @staticmethod
    async def _fail(updater: TaskUpdater, envelope: dict) -> None:
        await updater.add_artifact([new_data_part(envelope, media_type=JSON_MODE)])
        await updater.failed()


def _prior_payload(context: RequestContext) -> dict | None:
    history = context.current_task.history if context.current_task else []
    for message in history:
        for envelope in get_data_parts(list(message.parts)):
            if not isinstance(envelope, dict):
                continue
            skill_id = envelope.get("skill_id")
            payload = envelope.get("payload")
            if isinstance(skill_id, str) and isinstance(payload, dict):
                return payload
    return None
