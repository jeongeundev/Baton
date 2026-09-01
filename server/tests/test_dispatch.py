import inspect
from server.orchestrator import dispatch
from server.orchestrator.a2a_client import AgentReply

def test_advance_uses_gather_for_each_runnable_wave():
    source = inspect.getsource(dispatch.advance)
    assert "asyncio.gather" in source and "return_exceptions=True" in source

def test_advance_only_runs_discovery_resolved_steps():
    source = inspect.getsource(dispatch.advance)
    assert "resolution.resolved" in source and "registry.list_agents" not in source

def test_relay_uses_source_policy_and_registry_institution():
    source = inspect.getsource(dispatch._relay)
    assert ".policy.may_share" in source
    assert "source.agent.institution" in source
    assert "POLICY_BLOCKED" in source

def test_fraud_account_number_is_removed_from_public_reply():
    reply = AgentReply("bank-a", "file_relief_claim", "ok", {"receipt_number":"R1", "fraud_account":{"bank":"은행B", "account_number":"secret"}}, 1)
    public = dispatch._public_reply(reply)
    assert public.data == {"receipt_number":"R1", "fraud_account":{"bank":"은행B"}}

def test_deadline_basis_never_reads_agent_days():
    source = inspect.getsource(dispatch._create_deadline_work)
    assert "DEADLINE_SPECS" not in source and "days" not in source
