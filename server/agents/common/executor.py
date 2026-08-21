"""요청/응답 봉투 + 모든 Baton 에이전트의 Executor 베이스.

A2A 메시지를 자유 텍스트가 아니라 고정된 구조의 데이터로만 주고받는다.
구조가 고정되어 있어야 오케스트레이터가 응답 텍스트를 지시로 해석할 여지가 사라진다.
"""

import logging
from typing import TypedDict

from a2a.helpers import get_data_parts, new_data_message
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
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

    async def handle(self, skill_id: str, payload: dict) -> dict:
        raise NotImplementedError

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        envelope = await self._respond(context)
        await event_queue.enqueue_event(
            new_data_message(
                envelope,
                media_type=JSON_MODE,
                context_id=context.context_id,
                task_id=context.task_id,
            )
        )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        raise UnsupportedOperationError("Baton 에이전트는 취소를 지원하지 않는다")

    async def _respond(self, context: RequestContext) -> dict:
        try:
            request = parse_skill_request(context)
        except ValueError as exc:
            return failed("", "invalid_request", str(exc))

        skill_id = request["skill_id"]
        if skill_id not in self.skill_ids:
            return failed(skill_id, "unknown_skill", "이 에이전트가 선언하지 않은 스킬이다")

        try:
            data = await self.handle(skill_id, request["payload"])
        except SkillPayloadError as exc:
            return failed(skill_id, SkillPayloadError.code, str(exc))
        except Exception:
            # 내부 예외 내용은 응답에 싣지 않는다 — 로그에만 남긴다
            logger.exception("스킬 처리 실패: %s", skill_id)
            return failed(skill_id, "handler_error", "에이전트 처리 중 오류가 발생했다")

        return ok(skill_id, data)
