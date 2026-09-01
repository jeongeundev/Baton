"""금융사기 workflow 모듈의 trigger 계약."""

from server.orchestrator.workflows.fraud_emergency import detect_fraud_transfer


def test_trigger_returns_none_for_an_empty_transaction_profile():
    assert detect_fraud_transfer(
        {
            "transactions": [],
            "fetched_at": "2026-08-23T14:10:00+09:00",
            "period": {"from_date": "20260525", "to_date": "20260823"},
        }
    ) is None
