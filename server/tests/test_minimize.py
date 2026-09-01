import pytest
from server.orchestrator import audit, minimize

SESSION = "s-minimize"
PAYLOAD = {"name": "김도현", "nested": {"allowed": "yes", "secret": "no"}, "unknown": "no"}

def test_requires_and_consent_are_both_required():
    result = minimize.filter_payload(PAYLOAD, requires=frozenset({"name","nested.allowed","unknown"}), consent_fields=frozenset({"name","nested.allowed"}), session_id=SESSION, agent_id="agent", step_id="step")
    assert result == {"name": "김도현", "nested": {"allowed": "yes"}}

def test_unknown_field_is_blocked_and_only_path_is_audited():
    minimize.filter_payload(PAYLOAD, requires=frozenset({"name"}), consent_fields=frozenset({"name"}), session_id=SESSION, agent_id="agent", step_id="step")
    event = audit.list_events_of_type(session_id=SESSION, type=audit.FIELD_BLOCKED)[0]
    assert event.detail == {"agent_id":"agent", "step_id":"step", "blocked_fields":["nested.allowed","nested.secret","unknown"]}
    assert "김도현" not in str(event.detail) and "secret-value" not in str(event.detail)

@pytest.mark.parametrize("container", [[], (), {"hidden"}])
def test_container_at_allowed_leaf_is_blocked(container):
    result = minimize.filter_payload({"value": container}, requires=frozenset({"value"}), consent_fields=frozenset({"value"}), session_id=SESSION, agent_id="agent", step_id="step")
    assert result == {}

def test_filter_does_not_mutate_input_and_leaves_are_reusable():
    before = {"name":"김도현", "nested":{"allowed":"yes","secret":"no"}, "unknown":"no"}
    minimize.filter_payload(PAYLOAD, requires=frozenset(), consent_fields=frozenset(), session_id=SESSION, agent_id="agent", step_id="step")
    assert PAYLOAD == before
    assert dict(minimize.leaves(PAYLOAD))["nested.allowed"] == "yes"
