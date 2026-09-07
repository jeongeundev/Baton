"""서버 일괄 기동 — 에이전트 4종과 모의 마이데이터 서버를 한 프로세스에 마운트한다 (ADR-007).

같은 컨테이너에 있는 것은 배포 편의일 뿐이다. 에이전트 통신은 마운트 경로 위의 실제 HTTP
A2A 이며(ADR-001), 실서비스 전환은 레지스트리의 URL 교체다 — 그래서 카드의 URL 은
BATON_BASE_URL 로 조립한 절대 주소여야 한다.

기동: .venv/bin/python server/run.py
"""

import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# `python server/run.py` 로 실행하면 sys.path[0] 이 server/ 라 server 패키지를 찾지 못한다.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402
from fastapi import FastAPI  # noqa: E402
import httpx  # noqa: E402

from server.agents import (  # noqa: E402
    bank_a,
    bank_a_deposit,
    bank_a_loan,
    bank_b,
    bank_c_deposit,
    card_a,
    card_a_loan,
    card_b,
    card_c,
    credit_guard,
    fss_relief,
    savings_d_deposit,
    savings_d_loan,
)
from server.mydata import create_mydata_app  # noqa: E402
from server.orchestrator import registry  # noqa: E402
from server.orchestrator.main import create_orchestrator_app  # noqa: E402

BASE_URL_ENV = "BATON_BASE_URL"
DEFAULT_BASE_URL = "http://localhost:8000"
MYDATA_MOUNT_PATH = "/mydata"
PORT_ENV = "PORT"
DEFAULT_PORT = 8000

# 마운트 경로는 각 에이전트 모듈이 선언한다 (ARCHITECTURE 구성도의 하이픈 표기)
AGENT_MODULES = (
    bank_a,
    bank_b,
    fss_relief,
    credit_guard,
    card_a,
    card_b,
    card_c,
    card_a_loan,
    bank_a_loan,
    savings_d_loan,
    bank_c_deposit,
    bank_a_deposit,
    savings_d_deposit,
)


def reset_agent_demo_state() -> None:
    """실제 상태를 바꾸는 에이전트를 초기 상태로 되돌린다 (데모 전용)."""
    for module in AGENT_MODULES:
        reset = getattr(module, "reset_demo_state", None)
        if reset is not None:
            reset()


def runtime_port() -> int:
    return int(os.environ.get(PORT_ENV, DEFAULT_PORT))


def create_root_app() -> FastAPI:
    """루트 앱. 환경변수는 여기서만 읽어 각 에이전트에 넘긴다."""
    base_url = os.environ.get(BASE_URL_ENV, DEFAULT_BASE_URL)
    orchestrator = create_orchestrator_app()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Starlette mount 는 서브앱 lifespan 을 실행하지 않으므로 명시적으로 연결한다.
        async with orchestrator.router.lifespan_context(orchestrator):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url=base_url, timeout=10
            ) as http_client:
                # 같은 컨테이너 안에서도 카드 해석과 A2A 호출은 HTTP 인터페이스를 지난다.
                orchestrator.state.http_client = http_client
                # 에이전트의 가변 데모 상태를 되돌리는 유일한 경로다. 오케스트레이터가
                # 에이전트를 직접 import 하면 A2A 경계가 깨지므로 조립 지점인 여기서 넘긴다.
                orchestrator.state.reset_agent_demo_state = reset_agent_demo_state
                await registry.seed_registry(base_url=base_url, http_client=http_client)
                yield

    app = FastAPI(title="Baton 서버", lifespan=lifespan)
    mounts = [MYDATA_MOUNT_PATH]
    app.mount(MYDATA_MOUNT_PATH, create_mydata_app())
    for module in AGENT_MODULES:
        app.mount(module.MOUNT_PATH, module.create_app(base_url=base_url))
        mounts.append(module.MOUNT_PATH)

    @app.get("/health")
    async def health() -> dict:
        """배포 플랫폼의 헬스 체크와 심사 기간 상시 가동 확인용."""
        return {"status": "ok", "mounts": mounts}

    # 루트는 모든 경로와 매칭되므로 구체적인 서브앱과 /health 뒤, 반드시 마지막에 둔다.
    app.mount("/", orchestrator)
    mounts.append("/")

    return app


if __name__ == "__main__":
    load_dotenv()  # .env 가 없어도 기동은 계속된다
    import uvicorn

    uvicorn.run(create_root_app(), host="0.0.0.0", port=runtime_port())
