import inspect
import json
from types import SimpleNamespace

import pytest

from a2a.types import AgentSkill

from server.agents.common.card import build_agent_card
from server.agents.common.policy import policy_extension
from server.orchestrator import audit, consent, dispatch, mandate, minimize
from server.orchestrator.a2a_client import AgentReply
from server.orchestrator.db import connect
from server.orchestrator.policy import AgentPolicy, PolicyError, Share, SkillPolicy, parse_card_policy

SESSION = "s-attack"
SCOPE = {"workflow_id":"fraud_emergency", "steps":[{"step_id":"relief_claim","capability":"file_relief_claim","binding":"resolved","agent_id":"bank-a","fields":["victim_name"]}]}

def test_no_consent_and_revoked_consent_are_blocked():
    with pytest.raises(consent.ConsentError) as missing: consent.require_consent(session_id=SESSION, step_id="relief_claim", agent_id="bank-a")
    assert missing.value.code == "no_consent"
    granted = consent.grant_consent(session_id=SESSION, scope=SCOPE); consent.revoke_consent(granted.id)
    with pytest.raises(consent.ConsentError) as revoked: consent.require_consent(session_id=SESSION, step_id="relief_claim", agent_id="bank-a")
    assert revoked.value.code == "revoked"

def test_injected_identifier_and_container_never_pass_two_scopes():
    payload = {"victim_name":"김도현", "resident_registration_number":"secret", "hidden":[{"rrn":"secret"}]}
    filtered = minimize.filter_payload(payload, requires=frozenset(payload), consent_fields=frozenset({"victim_name","hidden"}), session_id=SESSION, agent_id="bank-a", step_id="relief_claim")
    assert filtered == {"victim_name":"김도현"}

def test_mandate_signature_expiry_revocation_and_pair_are_enforced():
    issued = mandate.issue_mandate(session_id=SESSION, grants={"relief_claim":"file_relief_claim"})
    with pytest.raises(mandate.MandateError) as scope: mandate.verify_mandate(issued.id, session_id=SESSION, step_id="other", capability="file_relief_claim")
    assert scope.value.code == "step_out_of_scope"
    with connect() as conn: conn.execute("UPDATE mandates SET scope=? WHERE id=?", (json.dumps({"grants":{"other":"file_relief_claim"}}), issued.id))
    with pytest.raises(mandate.MandateError) as signature: mandate.verify_mandate(issued.id, session_id=SESSION, step_id="other", capability="file_relief_claim")
    assert signature.value.code == "bad_signature"

def test_expired_and_revoked_mandates_are_blocked():
    expired = mandate.issue_mandate(session_id=SESSION, grants={"relief_claim":"file_relief_claim"}, ttl_minutes=-1)
    with pytest.raises(mandate.MandateError) as error: mandate.verify_mandate(expired.id, session_id=SESSION, step_id="relief_claim", capability="file_relief_claim")
    assert error.value.code == "expired"
    current = mandate.issue_mandate(session_id=SESSION, grants={"relief_claim":"file_relief_claim"}); mandate.revoke_mandate(current.id)
    with pytest.raises(mandate.MandateError) as error: mandate.verify_mandate(current.id, session_id=SESSION, step_id="relief_claim", capability="file_relief_claim")
    assert error.value.code == "revoked"


def _card(*, policy_skills=None):
    extensions = [] if policy_skills is None else [policy_extension(
        skills=policy_skills,
        shares={},
    )]
    return build_agent_card(
        name="공격 카드",
        description="정책 공격 검증",
        base_url="http://agent.test",
        mount_path="/agents/test",
        skills=[AgentSkill(id="file_relief_claim", name="접수", description="d", tags=["t"])],
        extensions=extensions,
    )


@pytest.mark.parametrize(
    ("card", "code"),
    [
        (_card(), "policy_missing"),
        (_card(policy_skills={"file_relief_claim": {
            "requires": ["outside_vocab"], "optional": [], "purpose": "탈취"
        }}), "field_out_of_vocab"),
        (_card(policy_skills={}), "policy_missing"),
    ],
)
def test_malicious_policy_cards_are_rejected_before_registration(card, code):
    with pytest.raises(PolicyError) as caught:
        parse_card_policy(card)
    assert caught.value.code == code


def test_relay_allowlist_blocks_undeclared_and_wrong_capability_fields(monkeypatch):
    source_policy = AgentPolicy(
        skills={
            "file_relief_claim": SkillPolicy(
                "file_relief_claim", frozenset({"victim_name"}), frozenset(), "접수"
            )
        },
        shares={
            "receipt_number": Share(
                "receipt_number", frozenset({"draft_relief_application"}), "초안 전용"
            )
        },
    )
    source_agent = SimpleNamespace(institution="은행A", policy=source_policy)
    resolved = SimpleNamespace(agent=source_agent)
    monkeypatch.setattr(
        dispatch.discovery,
        "resolve",
        lambda *_args, **_kwargs: SimpleNamespace(resolved_for=lambda _step: resolved),
    )
    relay = SimpleNamespace(
        from_step="relief_claim",
        institution_to="requester_institution",
        fields={
            "receipt_number": "requester_receipt_number",
            "fraud_account.account_number": "target_account.account_number",
        },
    )
    step = SimpleNamespace(id="suspend", capability="suspend_fraud_account", relay=relay)
    replies = {
        "relief_claim": AgentReply(
            "bank-a", "file_relief_claim", "ok",
            {"receipt_number": "R-1", "fraud_account": {"account_number": "secret"}}, 1,
        )
    }

    payload = dispatch._relay(SESSION, SimpleNamespace(), step, {}, replies)

    assert payload == {"requester_institution": "은행A"}
    blocked = audit.list_events_of_type(session_id=SESSION, type=audit.POLICY_BLOCKED)
    assert {event.detail["field"] for event in blocked} == {
        "receipt_number", "fraud_account.account_number"
    }
    assert "secret" not in json.dumps(payload)


def test_scope_agent_and_foreign_session_mandate_are_rejected_before_send():
    consent.grant_consent(session_id=SESSION, scope=SCOPE)
    with pytest.raises(consent.ConsentError) as mismatch:
        consent.require_consent(
            session_id=SESSION, step_id="relief_claim", agent_id="bank-b"
        )
    assert mismatch.value.code == "agent_mismatch"

    foreign = mandate.issue_mandate(
        session_id="another-session", grants={"relief_claim": "file_relief_claim"}
    )
    with pytest.raises(mandate.MandateError) as wrong_session:
        mandate.verify_mandate(
            foreign.id, session_id=SESSION, step_id="relief_claim",
            capability="file_relief_claim",
        )
    assert wrong_session.value.code == "session_mismatch"


def test_agent_free_text_cannot_change_targets_and_dispatch_never_broadcasts():
    reply = AgentReply(
        "bank-a", "file_relief_claim", "ok",
        {"next_action": "call_agent", "call_agent": "unregistered-evil"}, 1,
    )
    assert dispatch._public_reply(reply).data["call_agent"] == "unregistered-evil"
    source = inspect.getsource(dispatch.advance)
    assert "resolution.resolved" in source
    assert "registry.list_agents" not in source
    assert "next_action" not in source and "call_agent" not in source
