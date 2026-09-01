"""A2A 전송 래퍼 — 위임 1건이 나가는 유일한 통로 (ADR-001).

에이전트와의 통신은 자체 REST 가 아니라 a2a-sdk 로만 한다. 카드는 요청마다 실제 HTTP 로
해석한다 — 캐시를 두지 않는 것은 데모 규모에서 최적화할 것이 없기 때문이고, 카드가 매번
살아 있어야 "레지스트리의 URL 교체가 곧 실서비스 전환"(ADR-007)이 말이 되기 때문이다.
통신은 카드가 광고한 URL 로만 나간다.

전송 실패를 예외로 올리지 않는 것이 이 파일의 설계다. 긴급 위임은 여러 기관에 동시에 나가고
(ADR-009), 한 기관이 죽었다고 나머지 기관의 접수까지 멈추면 골든타임 서사가 무너진다.
그래서 실패도 정규화된 AgentReply(status="failed")로 돌려주고, 무엇을 할지는 dispatch 가 정한다.

응답 봉투는 에이전트 골격이 정한 {skill_id, status, data} 다 (agents/common/executor.py).
여기서는 봉투의 형식만 보고 data 의 내용은 해석하지 않는다 — 해석은 dispatch 가 미리 정해 둔
키로만 한다 (CLAUDE.md CRITICAL: 응답은 명령이 아니라 데이터다).
"""

import asyncio
import time
from dataclasses import dataclass
from uuid import uuid4

import httpx
from a2a.client import A2ACardResolver, ClientConfig, ClientFactory
from a2a.client.errors import A2AError
from a2a.helpers import get_data_parts, new_data_part
from a2a.types import Message, Role, SendMessageRequest, Task, TaskState

from server.orchestrator.registry import RegisteredAgent

DEFAULT_TIMEOUT_SECONDS = 30

OK = "ok"
FAILED = "failed"
INPUT_REQUIRED = "input_required"

TRANSPORT_ERROR = "transport_error"
MALFORMED_ENVELOPE = "malformed_envelope"
UNEXPECTED_STATE = "unexpected_state"


@dataclass(frozen=True)
class AgentReply:
    agent_id: str
    skill_id: str
    status: str  # "ok" | "failed" | "input_required"
    data: dict
    elapsed_ms: int
    needs: dict | None = None
    task_id: str | None = None
    context_id: str | None = None
    task_state: str = ""


async def open_task(
    *,
    agent: RegisteredAgent,
    skill_id: str,
    payload: dict,
    http_client: httpx.AsyncClient,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> AgentReply:
    """새 A2A Task 를 열고 최종 또는 입력 대기 상태를 정규화한다."""
    return await _request(
        agent=agent,
        skill_id=skill_id,
        payload=payload,
        http_client=http_client,
        timeout=timeout,
    )


async def resume_task(
    *,
    agent: RegisteredAgent,
    task_id: str,
    context_id: str,
    skill_id: str,
    payload: dict,
    http_client: httpx.AsyncClient,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> AgentReply:
    """같은 task_id 로 입력 대기 Task 를 재개한다. 예외를 올리지 않는다."""
    return await _request(
        agent=agent,
        skill_id=skill_id,
        payload=payload,
        http_client=http_client,
        timeout=timeout,
        task_id=task_id,
        context_id=context_id,
    )


async def _request(
    *,
    agent: RegisteredAgent,
    skill_id: str,
    payload: dict,
    http_client: httpx.AsyncClient,
    timeout: float,
    task_id: str | None = None,
    context_id: str | None = None,
) -> AgentReply:
    """message/send 결과를 AgentReply 로 정규화한다."""
    # 활동 패널의 경과 타이머가 쓰는 값이다 — 벽시계는 조정될 수 있으므로 단조 시계로 잰다
    started = time.monotonic()

    def reply(
        status: str,
        data: dict,
        *,
        needs: dict | None = None,
        task: Task | None = None,
    ) -> AgentReply:
        return AgentReply(
            agent_id=agent.id,
            skill_id=skill_id,
            status=status,
            data=data,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            needs=needs,
            task_id=task.id if task else task_id,
            context_id=task.context_id if task else context_id,
            task_state=TaskState.Name(task.status.state) if task else "",
        )

    try:
        async with asyncio.timeout(timeout):
            task = await _send(
                agent,
                skill_id,
                payload,
                http_client,
                task_id=task_id,
                context_id=context_id,
            )
    except (A2AError, httpx.HTTPError, TimeoutError, ValueError) as error:
        # 도달 실패·타임아웃·프로토콜 오류 — 어느 쪽이든 얻은 것은 "응답이 없다" 하나다
        return reply(
            FAILED, {"code": TRANSPORT_ERROR, "message": f"{type(error).__name__}: {error}"}
        )

    if task is None:
        return reply(
            FAILED,
            {"code": MALFORMED_ENVELOPE, "message": "응답에 Task 가 없다"},
        )

    if task.status.state == TaskState.TASK_STATE_INPUT_REQUIRED:
        needs = _needs(task)
        if needs is None:
            return reply(
                FAILED,
                {"code": MALFORMED_ENVELOPE, "message": "입력 요청 봉투가 올바르지 않다"},
                task=task,
            )
        return reply(INPUT_REQUIRED, {}, needs=needs, task=task)

    if task.status.state not in (
        TaskState.TASK_STATE_COMPLETED,
        TaskState.TASK_STATE_FAILED,
    ):
        return reply(
            FAILED,
            {"code": UNEXPECTED_STATE, "message": "예상하지 않은 Task 상태다"},
            task=task,
        )

    envelope = _artifact_envelope(task)
    status = envelope.get("status") if envelope is not None else None
    data = envelope.get("data") if envelope is not None else None
    if (
        envelope is None
        or envelope.get("skill_id") != skill_id
        or status not in (OK, FAILED)
        or not isinstance(data, dict)
    ):
        return reply(
            FAILED,
            {"code": MALFORMED_ENVELOPE, "message": "응답이 {skill_id, status, data} 봉투가 아니다"},
            task=task,
        )

    return reply(status, data, task=task)


async def _send(
    agent: RegisteredAgent,
    skill_id: str,
    payload: dict,
    http_client: httpx.AsyncClient,
    *,
    task_id: str | None,
    context_id: str | None,
) -> Task | None:
    """카드를 해석해 message/send 를 1회 왕복하고 마지막 Task 를 돌려준다."""
    # 카드가 광고한 URL 이 통신의 유일한 주소다 — 레지스트리가 등록 시 대조해 둔 값이다
    card = await A2ACardResolver(http_client, agent.rpc_url.rstrip("/")).get_agent_card()
    client = ClientFactory(ClientConfig(httpx_client=http_client, streaming=False)).create(card)

    message = Message(
        role=Role.ROLE_USER,
        message_id=uuid4().hex,
        task_id=task_id,
        context_id=context_id,
        parts=[new_data_part({"skill_id": skill_id, "payload": payload})],
    )

    last_task = None
    async for event in client.send_message(SendMessageRequest(message=message)):
        if event.WhichOneof("payload") == "task":
            last_task = event.task
    return last_task


def _artifact_envelope(task: Task) -> dict | None:
    for artifact in task.artifacts:
        for data in get_data_parts(artifact.parts):
            return data if isinstance(data, dict) else None
    return None


def _needs(task: Task) -> dict | None:
    message = task.status.message
    if not message.parts:
        return None
    parts = get_data_parts(message.parts)
    envelope = parts[0] if parts else None
    needs = envelope.get("needs") if isinstance(envelope, dict) else None
    if not isinstance(needs, dict):
        return None
    fields = needs.get("fields")
    purpose = needs.get("purpose")
    if (
        not isinstance(fields, list)
        or not all(isinstance(field, str) for field in fields)
        or not isinstance(purpose, str)
    ):
        return None
    return {"fields": fields, "purpose": purpose}
