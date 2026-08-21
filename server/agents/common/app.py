"""A2A 서브앱 팩토리 — 에이전트 1개 = FastAPI 서브앱 1개 (ADR-007)."""

from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCard
from fastapi import FastAPI


def create_agent_app(*, card: AgentCard, executor: AgentExecutor) -> FastAPI:
    """Agent Card 와 Executor 로 A2A 서브앱을 만든다.

    자체 REST 엔드포인트는 만들지 않는다 — 카드가 광고한 JSON-RPC 만 연다 (ADR-001).
    task 저장은 메모리로 충분하다 (데모 범위).
    """
    handler = DefaultRequestHandler(
        agent_executor=executor,
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )

    app = FastAPI(title=card.name)
    add_a2a_routes_to_fastapi(
        app,
        agent_card_routes=create_agent_card_routes(card),
        jsonrpc_routes=create_jsonrpc_routes(handler, rpc_url="/"),
    )
    return app
