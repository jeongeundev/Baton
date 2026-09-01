import json
from datetime import datetime, timedelta
import pytest
from server.orchestrator import consent, mandate, minimize
from server.orchestrator.db import connect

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
