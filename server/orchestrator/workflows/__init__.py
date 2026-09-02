"""Capability 기반 workflow 선언 타입과 레지스트리."""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from server.orchestrator import capabilities, minimize


class BindKind(StrEnum):
    PROFILE_INSTITUTION = "profile_institution"
    FROM_REPLY = "from_reply"
    ANY = "any"


@dataclass(frozen=True)
class Bind:
    kind: BindKind
    from_step: str | None = None
    path: str | None = None
    role: str | None = None

    @staticmethod
    def profile_institution() -> "Bind":
        return Bind(BindKind.PROFILE_INSTITUTION)

    @staticmethod
    def from_reply(step_id: str, path: str, *, role: str) -> "Bind":
        return Bind(BindKind.FROM_REPLY, from_step=step_id, path=path, role=role)

    @staticmethod
    def any() -> "Bind":
        return Bind(BindKind.ANY)


@dataclass(frozen=True)
class Relay:
    from_step: str
    fields: dict[str, str]
    institution_to: str | None = None


@dataclass(frozen=True)
class Choice:
    """동의 화면에서 사용자에게 물을 것. 무엇을 묻는지는 허브가 아니라 workflow가 안다."""

    key: str
    question: str
    options: dict[str, dict]


@dataclass(frozen=True)
class UserTask:
    """에이전트 위임이 아니라 사용자가 직접 해야 하는 일 (예: 경찰 신고)."""

    kind: str  # server/orchestrator/work.py 의 WorkKind 값
    title: str
    detail: dict


@dataclass(frozen=True)
class PayloadContext:
    session_id: str
    profile: dict
    diagnosis: dict  # 그 workflow 의 trigger 가 만든 진단 카드 전체
    choice: dict | None  # Choice.options 에서 사용자가 고른 항목. 선언 안 했으면 None


@dataclass(frozen=True)
class Step:
    id: str
    capability: str
    bind: Bind
    reason: str
    payload: Callable[[PayloadContext], dict]
    depends_on: str | None = None
    relay: Relay | None = None
    structured_only: bool = False
    deadline_spec: str | None = None


@dataclass(frozen=True)
class WorkflowDef:
    id: str
    title: str
    trigger: Callable[[dict], dict | None]
    steps: tuple[Step, ...]
    choice: Choice | None = None
    user_tasks: tuple[UserTask, ...] = ()

    def step(self, step_id: str) -> Step:
        for item in self.steps:
            if item.id == step_id:
                return item
        raise KeyError(step_id)

    def dependents_of(self, step_id: str) -> tuple[Step, ...]:
        return tuple(item for item in self.steps if item.depends_on == step_id)


class UnknownWorkflow(Exception):
    pass


def validate(workflow: WorkflowDef) -> None:
    step_ids = [step.id for step in workflow.steps]
    if len(step_ids) != len(set(step_ids)):
        raise ValueError(f"{workflow.id} workflow의 step id가 중복된다")
    known_steps = set(step_ids)
    for step in workflow.steps:
        if not capabilities.is_known(step.capability):
            raise ValueError(f"{workflow.id}/{step.id}의 capability가 알려지지 않았다")
        if step.depends_on is not None and step.depends_on not in known_steps:
            raise ValueError(f"{workflow.id}/{step.id}의 depends_on이 존재하지 않는다")
        if step.relay is not None and step.relay.from_step not in known_steps:
            raise ValueError(f"{workflow.id}/{step.id}의 relay source가 존재하지 않는다")

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(step_id: str) -> None:
        if step_id in visiting:
            raise ValueError(f"{workflow.id} workflow의 step 의존이 순환한다")
        if step_id in visited:
            return
        visiting.add(step_id)
        dependency = workflow.step(step_id).depends_on
        if dependency is not None:
            visit(dependency)
        visiting.remove(step_id)
        visited.add(step_id)

    for step_id in step_ids:
        visit(step_id)


def payload_paths(
    workflow: WorkflowDef, context: PayloadContext
) -> dict[str, frozenset[str]]:
    result = {}
    for step in workflow.steps:
        paths = {path for path, _ in minimize.leaves(step.payload(context))}
        if step.relay is not None:
            paths.update(step.relay.fields.values())
            if step.relay.institution_to is not None:
                paths.add(step.relay.institution_to)
        result[step.id] = frozenset(paths)
    return result


def _discover() -> dict[str, WorkflowDef]:
    """이 패키지의 모듈에서 WORKFLOW 를 모은다 — workflow 추가에 허브 수정이 필요 없어야 한다.

    모듈 이름 순으로 돌아 진단 카드의 순서가 실행마다 흔들리지 않게 한다.
    """
    found: dict[str, WorkflowDef] = {}
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda item: item.name):
        module = importlib.import_module(f"{__name__}.{info.name}")
        workflow = getattr(module, "WORKFLOW", None)
        if isinstance(workflow, WorkflowDef):
            found[workflow.id] = workflow
    return found


WORKFLOWS: dict[str, WorkflowDef] = _discover()
for _workflow in WORKFLOWS.values():
    validate(_workflow)


def get(workflow_id: str) -> WorkflowDef:
    try:
        return WORKFLOWS[workflow_id]
    except KeyError as error:
        raise UnknownWorkflow(f"알 수 없는 workflow다: {workflow_id}") from error


def all_workflows() -> list[WorkflowDef]:
    return list(WORKFLOWS.values())
