"""Workflow capability를 수행할 인증 기관을 결정론적으로 발견한다."""

from dataclasses import dataclass

from server.orchestrator import audit, profile, registry
from server.orchestrator.a2a_client import AgentReply
from server.orchestrator.minimize import leaves
from server.orchestrator.registry import RegisteredAgent
from server.orchestrator.workflows import BindKind, Step, WorkflowDef


@dataclass(frozen=True)
class Resolved:
    step: Step
    agent: RegisteredAgent
    bound_by: str


@dataclass(frozen=True)
class Pending:
    step: Step
    role: str
    depends_on: str


@dataclass(frozen=True)
class Skipped:
    step_id: str
    capability: str
    code: str
    reason: str


@dataclass(frozen=True)
class Resolution:
    workflow_id: str
    resolved: list[Resolved]
    pending: list[Pending]
    skipped: list[Skipped]

    def agent_for(self, step_id: str) -> RegisteredAgent | None:
        item = self.resolved_for(step_id)
        return item.agent if item is not None else None

    def resolved_for(self, step_id: str) -> Resolved | None:
        return next((item for item in self.resolved if item.step.id == step_id), None)

    def is_pending(self, step_id: str) -> bool:
        return any(item.step.id == step_id for item in self.pending)


def resolve(
    workflow: WorkflowDef,
    *,
    session_id: str,
    replies: dict[str, AgentReply] | None = None,
    record_audit: bool = True,
) -> Resolution:
    """각 step의 bind를 해석해 단일 인증 기관만 확정한다."""
    replies = replies or {}
    resolved: list[Resolved] = []
    pending: list[Pending] = []
    skipped: list[Skipped] = []

    for step in workflow.steps:
        viable = {item.step.id for item in resolved} | {item.step.id for item in pending}
        if step.depends_on is not None and step.depends_on not in viable:
            skipped.append(
                _skip(
                    step,
                    "unmet_dependency",
                    f"선행 step {step.depends_on}이 발견되지 않아 실행할 수 없다",
                )
            )
            continue

        institution: str | None = None
        if step.bind.kind is BindKind.PROFILE_INSTITUTION:
            stored = profile.load_profile(session_id)
            if stored is None or not stored.get("institution_name"):
                skipped.append(_skip(step, "not_bindable", "프로필 기관을 확인할 수 없다"))
                continue
            institution = stored["institution_name"]
            bound_by = BindKind.PROFILE_INSTITUTION.value
        elif step.bind.kind is BindKind.ANY:
            bound_by = BindKind.ANY.value
        else:
            source_step = step.bind.from_step
            if source_step not in replies:
                pending.append(
                    Pending(
                        step=step,
                        role=step.bind.role or "",
                        depends_on=source_step or step.depends_on or "",
                    )
                )
                continue
            reply = replies[source_step]
            institution = _reply_value(reply, step.bind.path)
            if institution is None:
                skipped.append(
                    _skip(step, "not_bindable", "선행 응답에서 대상 기관을 확인할 수 없다")
                )
                continue
            bound_by = f"from_reply:{source_step}.{step.bind.path}"

        candidates = registry.find_by_capability(
            step.capability, session_id=session_id, institution=institution
        )
        if not candidates:
            reason = (
                f"{institution}에 등록·인증된 {step.capability} 기관이 없다"
                if institution is not None
                else f"등록·인증된 {step.capability} 기관이 없다"
            )
            skipped.append(_skip(step, "not_found", reason))
            continue
        if len(candidates) > 1:
            skipped.append(
                _skip(step, "ambiguous", f"{step.capability} 후보 기관이 복수다")
            )
            continue

        item = Resolved(step=step, agent=candidates[0], bound_by=bound_by)
        resolved.append(item)
        if record_audit and step.bind.kind is BindKind.FROM_REPLY:
            audit.record(
                session_id=session_id,
                actor="hub",
                type=audit.AGENT_DISCOVERED,
                detail={
                    "step_id": step.id,
                    "capability": step.capability,
                    "agent_id": item.agent.id,
                    "name": item.agent.name,
                    "bound_by": bound_by,
                    "institution": institution,
                },
            )

    result = Resolution(workflow.id, resolved, pending, skipped)
    if record_audit:
        _record_audit(session_id, result)
    return result


def _reply_value(reply: AgentReply, path: str | None) -> str | None:
    if reply.status != "ok" or path is None:
        return None
    value = dict(leaves(reply.data)).get(path)
    if not isinstance(value, str) or not value.strip():
        return None
    return value


def _skip(step: Step, code: str, reason: str) -> Skipped:
    return Skipped(step_id=step.id, capability=step.capability, code=code, reason=reason)


def _record_audit(session_id: str, result: Resolution) -> None:
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.ROUTED,
        detail={
            "workflow_id": result.workflow_id,
            "resolved": [
                {
                    "step_id": item.step.id,
                    "capability": item.step.capability,
                    "agent_id": item.agent.id,
                    "name": item.agent.name,
                    "reason": item.step.reason,
                    "bound_by": item.bound_by,
                }
                for item in result.resolved
            ],
            "pending": [
                {
                    "step_id": item.step.id,
                    "capability": item.step.capability,
                    "role": item.role,
                    "depends_on": item.depends_on,
                }
                for item in result.pending
            ],
            "skipped": [
                {
                    "step_id": item.step_id,
                    "capability": item.capability,
                    "code": item.code,
                    "reason": item.reason,
                }
                for item in result.skipped
            ],
        },
    )
    for item in result.pending:
        audit.record(
            session_id=session_id,
            actor="hub",
            type=audit.DISCOVERY_PENDING,
            detail={
                "step_id": item.step.id,
                "capability": item.step.capability,
                "role": item.role,
                "depends_on": item.depends_on,
            },
        )
