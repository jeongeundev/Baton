"""저장 프로필 진단을 실행하고 Work·감사 기록을 남긴다.

허브는 어떤 workflow 도 직접 알지 않는다. 등록된 workflow 의 trigger 를 전부 돌려 성립한
카드를 모으고, 카드에서 읽는 것은 공통 계약 네 개(workflow_id·title·summary·actionable)뿐이다.
카드 안의 나머지는 그 workflow 소관이라 허브가 해석하지 않는다.
"""

from dataclasses import dataclass

from server.orchestrator import audit, profile, work, workflows
from server.orchestrator.work import Work, WorkKind, WorkStatus


@dataclass(frozen=True)
class DiagnosedCard:
    card: dict
    work: Work | None


def diagnose(session_id: str) -> list[DiagnosedCard]:
    """등록된 모든 workflow 의 trigger 를 돌려 성립한 카드를 모은다.

    성립한 것이 없으면 빈 목록이다 — "이상 없음" 카드를 허브가 지어내지 않는다.
    """
    stored = profile.load_profile(session_id)
    if stored is None:
        raise ValueError(
            f"세션 {session_id} 의 프로필이 없다 — 마이데이터 수신이 먼저다"
        )

    # 재진입 보호는 세션이 아니라 workflow 단위다 — 뒤늦게 성립한 업무도 진단돼야 한다
    diagnosed = {
        item.workflow_id: item
        for item in work.list_works(session_id)
        if item.kind is WorkKind.DIAGNOSIS
    }

    cards = []
    for workflow in workflows.all_workflows():
        existing = diagnosed.get(workflow.id)
        if existing is not None:
            cards.append(DiagnosedCard(card=existing.detail, work=existing))
            continue
        card = workflow.trigger(stored)
        if card is None:
            continue
        cards.append(_record(session_id, workflow_id=workflow.id, card=card))
    return cards


def _record(session_id: str, *, workflow_id: str, card: dict) -> DiagnosedCard:
    card = {**card, "workflow_id": workflow_id}
    created = (
        work.create_work(
            session_id=session_id,
            kind=WorkKind.DIAGNOSIS,
            title=card["title"],
            status=WorkStatus.DIAGNOSED,
            detail=card,
            workflow_id=workflow_id,
        )
        if card["actionable"]
        else None
    )
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DIAGNOSED,
        detail={
            "workflow_id": workflow_id,
            "title": card["title"],
            "summary": card["summary"],
            "actionable": card["actionable"],
        },
        work_id=created.id if created else None,
    )
    return DiagnosedCard(card=card, work=created)
