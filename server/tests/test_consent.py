"""착수 동의 게이트(server/orchestrator/consent.py) 검증 — 승인 ① (ADR-006).

증명 대상은 넷이다.
(1) 동의 범위는 라우팅이 고른 에이전트와 각 에이전트가 받을 필드를 그대로 담는다 —
    동의 카드가 이 값을 보여준다.
(2) 동의가 있으면 그 범위 안의 에이전트에 대해 require_consent 가 통과한다.
(3) 세션당 활성 동의는 하나다 — 새로 승인하면 이전 것은 철회된다.
(4) 승인·철회가 감사 로그에 남는다.

차단(동의 없음·범위 밖·철회 후)의 증명은 test_guards_attacks.py 에 있다.
"""

from server.orchestrator import audit, consent, minimize
from server.orchestrator.db import now
from server.orchestrator.policy import AgentPolicy
from server.orchestrator.registry import RegisteredAgent
from server.orchestrator.routing import Selection

SESSION_ID = "s-1"


def _selection(agent_id: str, skill_id: str) -> Selection:
    agent = RegisteredAgent(
        id=agent_id,
        name=agent_id,
        card_url=f"http://baton.test/agents/{agent_id}/.well-known/agent-card.json",
        rpc_url=f"http://baton.test/agents/{agent_id}",
        skills=[{"id": skill_id, "name": skill_id, "description": "", "tags": []}],
        institution=None,
        registered_at=now(),
        registered_by="test",
        policy=AgentPolicy(skills={}, shares={}),
    )
    return Selection(
        agent_id=agent_id,
        skill_id=skill_id,
        reason="테스트",
        depends_on=None,
        structured_only=False,
        agent=agent,
    )


SELECTIONS = [
    _selection("bank-a", "file_relief_claim"),
    _selection("fss-relief", "draft_relief_application"),
]


def _events(type: str) -> list[audit.AuditEvent]:
    return [event for event in audit.list_events(session_id=SESSION_ID) if event.type == type]


def test_scope_lists_the_selected_agents_and_the_fields_each_receives():
    scope = consent.build_consent_scope(SELECTIONS)

    assert scope["agents"] == ["bank-a", "fss-relief"]
    assert scope["fields"]["bank-a"] == sorted(minimize.AGENT_FIELD_SCOPES["bank-a"])
    assert scope["fields"]["fss-relief"] == sorted(minimize.AGENT_FIELD_SCOPES["fss-relief"])


def test_granted_consent_becomes_the_active_one():
    granted = consent.grant_consent(
        session_id=SESSION_ID, scope=consent.build_consent_scope(SELECTIONS)
    )

    active = consent.get_active_consent(SESSION_ID)
    assert active == granted
    assert active.revoked_at is None


def test_require_consent_passes_for_an_agent_inside_the_scope():
    granted = consent.grant_consent(
        session_id=SESSION_ID, scope=consent.build_consent_scope(SELECTIONS)
    )

    assert consent.require_consent(session_id=SESSION_ID, agent_id="bank-a") == granted


def test_a_new_grant_revokes_the_previous_one():
    """세션당 활성 동의는 하나다 — 이전 동의가 살아 있으면 범위가 두 벌이 된다."""
    first = consent.grant_consent(session_id=SESSION_ID, scope={"agents": ["bank-a"], "fields": {}})
    second = consent.grant_consent(
        session_id=SESSION_ID, scope=consent.build_consent_scope(SELECTIONS)
    )

    assert consent.get_active_consent(SESSION_ID) == second
    assert [event.detail["consent_id"] for event in _events(audit.CONSENT_REVOKED)] == [first.id]


def test_grant_and_revoke_are_recorded():
    granted = consent.grant_consent(
        session_id=SESSION_ID, scope=consent.build_consent_scope(SELECTIONS)
    )
    consent.revoke_consent(granted.id)

    assert _events(audit.CONSENT_GRANTED)[0].detail["agents"] == ["bank-a", "fss-relief"]
    assert _events(audit.CONSENT_REVOKED)[0].detail["consent_id"] == granted.id


def test_revoking_twice_is_idempotent():
    granted = consent.grant_consent(
        session_id=SESSION_ID, scope={"agents": ["bank-a"], "fields": {}}
    )

    first = consent.revoke_consent(granted.id)
    assert consent.revoke_consent(granted.id).revoked_at == first.revoked_at
