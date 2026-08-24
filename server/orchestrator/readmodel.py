"""brain 에 노출하는 세션 읽기 모델 (ADR-003).

brain 이 실행 모듈(work·registry 등)을 직접 import 하지 않게 하는 자리다. 여기 있는 것은
조회뿐이므로, 도구 결과에 지시문이 섞여도 LLM 이 닿을 수 있는 것은 읽기가 전부다 (ADR-006).
"""

from dataclasses import asdict

from server.orchestrator import audit, registry, session, work


def read_context(session_id: str) -> dict:
    """공개된 읽기 모델 네 가지를 한 세션 범위에서 구조화해 반환한다."""
    session.require_session(session_id)
    works = work.list_works(session_id)
    diagnosed = next(
        (item for item in works if item.kind is work.WorkKind.DIAGNOSIS), None
    )
    return {
        "diagnosis": diagnosed.detail if diagnosed else None,
        "works": [asdict(item) for item in works],
        "audit_events": [asdict(item) for item in audit.list_events(session_id=session_id)],
        "registered_agents": [
            {
                "id": item.id,
                "name": item.name,
                "institution": item.institution,
                "skills": item.skills,
            }
            for item in registry.list_agents(session_id=session_id)
        ],
    }
