"""위임장(server/orchestrator/mandate.py) 검증 — 승인 ② (ADR-006: Scope·Audit·Reversal).

증명 대상은 넷이다.
(1) 발급된 위임장은 허가한 (에이전트, 행위) 쌍에 대해서만, 그리고 발급된 세션에서만 검증을
    통과한다 (Scope).
(2) 만료 시각은 TTL 로 정해지고 서명은 범위·시각을 함께 덮는다.
(3) 발급·철회가 감사 로그에 남는다 (Audit).
(4) 철회는 언제든 가능하고 멱등이다 (Reversal).

차단(없음·만료·변조·철회·범위 밖·세션 교차)의 증명은 test_guards_attacks.py 에 있다.
"""

import hmac
import json
from datetime import datetime, timedelta

from server.orchestrator import audit, mandate

SESSION_ID = "s-1"
GRANTS = {"relief_claim": "file_relief_claim", "relief_draft": "draft_relief_application"}


def _issue(**overrides) -> mandate.Mandate:
    kwargs = {"session_id": SESSION_ID, "grants": GRANTS}
    return mandate.issue_mandate(**{**kwargs, **overrides})


def _events(type: str) -> list[audit.AuditEvent]:
    return [event for event in audit.list_events(session_id=SESSION_ID) if event.type == type]


def test_scope_carries_the_skill_ids_each_agent_may_run():
    """범위는 (에이전트, 행위) 쌍이다 — 목록 둘이 아니라 에이전트별 허용 스킬이다."""
    issued = _issue()

    assert issued.scope == {"grants": GRANTS}


def test_verify_passes_for_a_granted_pair_in_the_issuing_session():
    issued = _issue()

    assert (
        mandate.verify_mandate(
            issued.id, session_id=SESSION_ID, step_id="relief_claim", capability="file_relief_claim"
        )
        == issued
    )


def test_expiry_follows_the_ttl():
    issued = _issue(ttl_minutes=10)

    elapsed = datetime.fromisoformat(issued.expires_at) - datetime.fromisoformat(issued.issued_at)
    assert elapsed == timedelta(minutes=10)


def test_default_ttl_is_used_when_not_given():
    issued = _issue()

    elapsed = datetime.fromisoformat(issued.expires_at) - datetime.fromisoformat(issued.issued_at)
    assert elapsed == timedelta(minutes=mandate.DEFAULT_TTL_MINUTES)


def test_signature_is_an_hmac_over_the_identity_scope_and_validity(monkeypatch):
    """서명이 덮는 것이 무엇인지가 곧 변조 방어 범위다."""
    monkeypatch.setenv(mandate.MANDATE_SECRET_ENV, "test-secret")
    issued = _issue()

    canonical = json.dumps(
        {
            "id": issued.id,
            "session_id": issued.session_id,
            "scope": issued.scope,
            "issued_at": issued.issued_at,
            "expires_at": issued.expires_at,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    assert issued.signature == hmac.new(b"test-secret", canonical.encode(), "sha256").hexdigest()


def test_issue_and_revoke_are_recorded():
    issued = _issue()
    mandate.revoke_mandate(issued.id)

    assert _events(audit.MANDATE_ISSUED)[0].detail["grants"] == GRANTS
    assert _events(audit.MANDATE_REVOKED)[0].detail["mandate_id"] == issued.id


def test_revoking_twice_is_idempotent():
    issued = _issue()

    first = mandate.revoke_mandate(issued.id)
    assert mandate.revoke_mandate(issued.id).revoked_at == first.revoked_at
