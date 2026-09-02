import pytest
from server.orchestrator import audit, consent
from server.orchestrator.db import now
from server.orchestrator.discovery import Pending, Resolution, Resolved
from server.orchestrator.policy import AgentPolicy, SkillPolicy
from server.orchestrator.registry import RegisteredAgent
from server.orchestrator.workflows import Bind, Step

SESSION = "s-consent"
def _step(step_id, capability, bind=Bind.any()): return Step(step_id, capability, bind, "법적 사유", lambda _: {})
def _agent():
    skill = SkillPolicy("file_relief_claim", frozenset({"victim_name"}), frozenset(), "접수")
    return RegisteredAgent(id="bank-a", name="은행A", card_url="http://x/card", rpc_url="http://x", skills=[{"id":"file_relief_claim","name":"접수"}], institution="은행A", registered_at=now(), registered_by="test", policy=AgentPolicy({"file_relief_claim":skill}, {}))
RELIEF = _step("relief_claim", "file_relief_claim")
SUSPEND = _step("suspend", "suspend_fraud_account", Bind.from_reply("relief_claim", "fraud_account.bank", role="수취은행"))

def _scope():
    resolution = Resolution("fraud_emergency", [Resolved(RELIEF, _agent(), "any")], [Pending(SUSPEND, "수취은행", "relief_claim")], [])
    return consent.build_consent_scope(resolution, payload_paths={"relief_claim":frozenset(), "suspend":frozenset({"target_account.bank"})})

def test_scope_uses_resolved_policy_and_pending_payload_ceiling():
    scope = _scope(); resolved, pending = scope["steps"]
    assert resolved["fields"] == ["victim_name"] and resolved["binding"] == "resolved"
    assert pending["fields"] == ["target_account.bank"] and pending["binding"] == "pending" and pending["role"] == "수취은행"

def test_resolved_agent_must_match_but_pending_accepts_discovered_agent():
    granted = consent.grant_consent(session_id=SESSION, scope=_scope())
    assert consent.require_consent(session_id=SESSION, step_id="relief_claim", agent_id="bank-a") == granted
    with pytest.raises(consent.ConsentError, match="다르다") as error: consent.require_consent(session_id=SESSION, step_id="relief_claim", agent_id="bank-b")
    assert error.value.code == "agent_mismatch"
    assert consent.require_consent(session_id=SESSION, step_id="suspend", agent_id="bank-b") == granted

def test_step_out_of_scope_is_denied():
    consent.grant_consent(session_id=SESSION, scope=_scope())
    with pytest.raises(consent.ConsentError) as error: consent.require_consent(session_id=SESSION, step_id="other", agent_id="bank-a")
    assert error.value.code == "step_out_of_scope"

def test_new_grant_revokes_old_and_revoke_is_idempotent():
    first = consent.grant_consent(session_id=SESSION, scope=_scope())
    second = consent.grant_consent(session_id=SESSION, scope=_scope())
    assert consent.get_active_consent(SESSION) == second
    revoked = consent.revoke_consent(second.id)
    assert consent.revoke_consent(second.id).revoked_at == revoked.revoked_at
    assert audit.list_events_of_type(session_id=SESSION, type=audit.CONSENT_REVOKED)[0].detail["consent_id"] == first.id

def test_extend_updates_the_active_row_without_creating_another():
    granted = consent.grant_consent(session_id=SESSION, scope=_scope())
    extended = consent.extend_consent(session_id=SESSION, step_id="relief_claim", fields=["address"])
    assert extended.id == granted.id
    assert consent.granted_fields(extended, "relief_claim") == frozenset({"victim_name", "address"})
    assert len(consent._list(SESSION)) == 1

def test_extend_rejects_step_outside_scope():
    consent.grant_consent(session_id=SESSION, scope=_scope())
    with pytest.raises(consent.ConsentError) as error:
        consent.extend_consent(session_id=SESSION, step_id="other", fields=["address"])
    assert error.value.code == "step_out_of_scope"

def test_grant_records_the_workflow_it_consented_to():
    granted = consent.grant_consent(session_id=SESSION, scope=_scope())
    event = audit.list_events_of_type(session_id=SESSION, type=audit.CONSENT_GRANTED)[0]
    assert event.detail["consent_id"] == granted.id
    # 새로고침한 화면이 어느 workflow 를 진행 중이었는지 되찾을 곳은 이 기록뿐이다
    assert event.detail["workflow_id"] == "fraud_emergency"
