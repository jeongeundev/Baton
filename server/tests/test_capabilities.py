import pytest

from server.orchestrator import capabilities, dispatch, minimize


def test_capability_ids_match_their_registry_keys():
    assert all(key == value.id for key, value in capabilities.CAPABILITIES.items())


def test_fields_vocab_matches_existing_agent_scopes():
    assert capabilities.get("file_relief_claim").fields_vocab == minimize.AGENT_FIELD_SCOPES[
        "bank-a"
    ]
    assert capabilities.get(
        "suspend_fraud_account"
    ).fields_vocab == minimize.AGENT_FIELD_SCOPES["bank-b"]
    assert capabilities.get(
        "draft_relief_application"
    ).fields_vocab == minimize.AGENT_FIELD_SCOPES["fss-relief"]
    assert capabilities.get(
        "register_identity_theft_block"
    ).fields_vocab == minimize.AGENT_FIELD_SCOPES["credit-guard"] | {"address"}


def test_receipt_keys_match_existing_dispatch_configuration():
    assert capabilities.get("file_relief_claim").receipt_key == dispatch.RECEIPT_KEYS["bank-a"]
    assert capabilities.get("suspend_fraud_account").receipt_key == dispatch.RECEIPT_KEYS["bank-b"]
    assert (
        capabilities.get("register_identity_theft_block").receipt_key
        == dispatch.RECEIPT_KEYS["credit-guard"]
    )
    assert capabilities.get("draft_relief_application").receipt_key is None
    assert "fss-relief" not in dispatch.RECEIPT_KEYS


def test_result_types_match_existing_dispatch_configuration():
    assert capabilities.get("file_relief_claim").result_type == dispatch.RESULT_TYPES["bank-a"]
    assert capabilities.get("suspend_fraud_account").result_type == dispatch.RESULT_TYPES["bank-b"]
    assert (
        capabilities.get("draft_relief_application").result_type
        == dispatch.RESULT_TYPES["fss-relief"]
    )
    assert (
        capabilities.get("register_identity_theft_block").result_type
        == dispatch.RESULT_TYPES["credit-guard"]
    )


def test_get_rejects_unknown_capability():
    with pytest.raises(capabilities.UnknownCapability):
        capabilities.get("없는-id")


def test_is_known_reports_registry_membership():
    assert capabilities.is_known("file_relief_claim") is True
    assert capabilities.is_known("없는-id") is False


def test_in_vocab_returns_only_unknown_fields():
    assert capabilities.in_vocab("file_relief_claim", ["victim_name", "secret"]) == {
        "secret"
    }


def test_fields_vocab_contains_only_nonempty_paths_without_whitespace():
    for capability in capabilities.CAPABILITIES.values():
        assert all(
            isinstance(field, str) and field and not any(character.isspace() for character in field)
            for field in capability.fields_vocab
        )
