"""Capability 기반 workflow 선언 타입과 레지스트리."""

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
class PayloadContext:
    session_id: str
    profile: dict
    transaction: dict
    fraud_type: dict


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


from server.orchestrator.workflows.fraud_emergency import WORKFLOW as FRAUD_EMERGENCY

WORKFLOWS: dict[str, WorkflowDef] = {FRAUD_EMERGENCY.id: FRAUD_EMERGENCY}
for _workflow in WORKFLOWS.values():
    validate(_workflow)


def get(workflow_id: str) -> WorkflowDef:
    try:
        return WORKFLOWS[workflow_id]
    except KeyError as error:
        raise UnknownWorkflow(f"알 수 없는 workflow다: {workflow_id}") from error


def all_workflows() -> list[WorkflowDef]:
    return list(WORKFLOWS.values())
