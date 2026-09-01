"""저장 프로필 진단을 실행하고 Work·감사 기록을 남긴다."""

from dataclasses import dataclass
from datetime import datetime

from server.orchestrator import audit, profile, work, workflows
from server.orchestrator.work import Work, WorkKind, WorkStatus
from server.orchestrator.workflows.fraud_emergency import (
    WITHDRAWAL,
    _card,
    detect_fraud_transfer,
    format_krw,
    mask_counterparty,
)


@dataclass(frozen=True)
class DiagnosisResult:
    card: dict
    work: Work | None


def diagnose(session_id: str) -> DiagnosisResult:
    """저장된 요약 프로필에서 이상거래를 찾아 진단 카드를 만든다."""
    stored = profile.load_profile(session_id)
    if stored is None:
        raise ValueError(
            f"세션 {session_id} 의 프로필이 없다 — 마이데이터 수신이 먼저다"
        )
    existing = next(
        (item for item in work.list_works(session_id) if item.kind is WorkKind.DIAGNOSIS),
        None,
    )
    if existing is not None:
        return DiagnosisResult(card=existing.detail, work=existing)

    matched = next(
        ((workflow, card) for workflow in workflows.all_workflows()
         if (card := workflow.trigger(stored)) is not None),
        None,
    )
    workflow_id = matched[0].id if matched else None
    card = matched[1] if matched else None
    if card is not None:
        card = {**card, "workflow_id": workflow_id}
    if card is None:
        withdrawals = [
            item for item in stored["transactions"] if item["trans_type"] == WITHDRAWAL
        ]
        card = _card(
            None,
            [],
            withdrawals=withdrawals,
            base_date=datetime.fromisoformat(stored["fetched_at"]).date(),
            period=stored["period"],
        )

    created = (
        work.create_work(
            session_id=session_id,
            kind=WorkKind.DIAGNOSIS,
            title=card["summary"],
            status=WorkStatus.DIAGNOSED,
            detail=card,
            workflow_id=workflow_id,
        )
        if card["suspicious"]
        else None
    )
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DIAGNOSED,
        detail={
            "suspicious": card["suspicious"],
            "confidence": card["confidence"],
            "signals": [signal["id"] for signal in card["signals"]],
            "reviewed_count": card["baseline"]["reviewed_count"],
            "workflow_id": workflow_id,
        },
        work_id=created.id if created else None,
    )
    return DiagnosisResult(card=card, work=created)
