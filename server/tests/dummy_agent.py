"""골격 검증용 더미 에이전트 (테스트 전용).

server/agents/ 아래에는 실제 에이전트 4종만 온다 — 골격만 확인하는 더미는 여기에 둔다.
배포 형태(오케스트레이터에 서브앱으로 마운트, ADR-007) 그대로 조립해서 검증한다.
"""

from a2a.types import AgentSkill
from fastapi import FastAPI

from server.agents.common.app import create_agent_app
from server.agents.common.card import build_agent_card
from server.agents.common.executor import BatonAgentExecutor, NeedsInput, SkillPayloadError

DUMMY_BASE_URL = "http://agent.test"
DUMMY_MOUNT_PATH = "/agents/dummy"

DUMMY_SKILLS = [
    AgentSkill(id="echo", name="에코", description="받은 payload 를 그대로 돌려준다", tags=["test"]),
    AgentSkill(id="boom", name="폭발", description="처리 중 예외를 던진다", tags=["test"]),
    AgentSkill(id="picky", name="까다로움", description="정형을 벗어난 payload 를 거절한다", tags=["test"]),
    AgentSkill(id="needy", name="추가 확인", description="추가 입력을 요청한다", tags=["test"]),
]


class DummyExecutor(BatonAgentExecutor):
    skill_ids = frozenset({"echo", "boom", "picky", "needy"})

    def __init__(self) -> None:
        self.handled: list[str] = []

    async def handle(
        self, skill_id: str, payload: dict, prior: dict | None = None
    ) -> dict | NeedsInput:
        self.handled.append(skill_id)
        if skill_id == "boom":
            raise RuntimeError("의도된 실패")
        if skill_id == "picky":
            raise SkillPayloadError("amount: 필수 항목이 빠졌다")
        if skill_id == "needy":
            if prior is None:
                return NeedsInput(fields=("extra",), purpose="추가 확인이 필요하다")
            return {"echo": {**prior, **payload}}
        return {"echo": payload}


def build_dummy_agent() -> tuple[FastAPI, DummyExecutor]:
    """더미 에이전트를 마운트한 부모 앱과 실행기를 돌려준다."""
    executor = DummyExecutor()
    card = build_agent_card(
        name="더미 에이전트",
        description="골격 검증용",
        base_url=DUMMY_BASE_URL,
        mount_path=DUMMY_MOUNT_PATH,
        skills=DUMMY_SKILLS,
    )
    parent = FastAPI()
    parent.mount(DUMMY_MOUNT_PATH, create_agent_app(card=card, executor=executor))
    return parent, executor
