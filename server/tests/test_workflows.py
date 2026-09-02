"""Capability 기반 workflow 정의와 금융사기 workflow 계약."""

from dataclasses import replace

import pytest

from server.orchestrator import capabilities, minimize
from server.orchestrator.workflows import (
    Bind,
    Choice,
    PayloadContext,
    Relay,
    Step,
    UserTask,
    WorkflowDef,
    all_workflows,
    get,
    payload_paths,
    validate,
)
from server.orchestrator.workflows.fraud_emergency import (
    FRAUD_TYPES,
    WORKFLOW,
    build_block_payload,
    build_draft_payload,
    build_relief_claim_payload,
    build_suspend_payload,
    detect_fraud_transfer,
    format_krw,
    mask_counterparty,
)

OCCURRED_AT = "2026-08-23T14:02:00"
AMOUNT_KRW = 4_980_000
HOLDER = {
    "name": "김도현",
    "birth_date": "1991-04-17",
    "address": "서울특별시 강남구 테헤란로 1",
    "phone": "02-3456-7890",
    "mobile": "010-2345-6789",
    "email": "dohyun@example.test",
    "resident_registration_number": "910417-1234567",
}
STORED_PROFILE = {
    "org_code": "B010000001",
    "institution_name": "은행A",
    "holder": HOLDER,
    "accounts": [
        {
            "account_num": "110-2345-678901",
            "prod_name": "입출금통장",
            "account_type": "1000",
            "account_status": "01",
            "seqno": "1",
        }
    ],
    "primary_account_num": "110-2345-678901",
    "transactions": [],
    "period": {"from_date": "20260525", "to_date": "20260823"},
    "fetched_at": "2026-08-23T14:10:00+09:00",
}
TRANSACTION = {
    "occurred_at": OCCURRED_AT,
    "amount_krw": AMOUNT_KRW,
    "channel": "인터넷뱅킹",
    "counterparty_masked": "박*훈",
}
# trigger 가 만드는 진단 카드 중 payload builder 가 읽는 부분만 추린 것이다
DIAGNOSIS_CARD = {
    "suspicious": True,
    "transaction": TRANSACTION,
    "workflow_id": "fraud_emergency",
}


@pytest.fixture
def context() -> PayloadContext:
    return PayloadContext(
        session_id="s-workflow",
        profile=STORED_PROFILE,
        diagnosis=DIAGNOSIS_CARD,
        choice=FRAUD_TYPES["prosecutor_impersonation"],
    )


def test_workflow_definition_is_valid_and_capability_based():
    validate(WORKFLOW)
    assert get("fraud_emergency") is WORKFLOW
    assert len({step.id for step in WORKFLOW.steps}) == len(WORKFLOW.steps)
    assert all(capabilities.is_known(step.capability) for step in WORKFLOW.steps)
    assert WORKFLOW.step("suspend").depends_on == "relief_claim"
    assert WORKFLOW.dependents_of("relief_claim") == (WORKFLOW.step("suspend"),)


@pytest.mark.parametrize(
    "broken",
    [
        WorkflowDef(
            id="duplicate",
            title="duplicate",
            trigger=lambda _: None,
            steps=(
                Step("same", "file_relief_claim", Bind.any(), "", lambda _: {}),
                Step("same", "file_relief_claim", Bind.any(), "", lambda _: {}),
            ),
        ),
        WorkflowDef(
            id="missing-dependency",
            title="missing-dependency",
            trigger=lambda _: None,
            steps=(
                Step(
                    "one",
                    "file_relief_claim",
                    Bind.any(),
                    "",
                    lambda _: {},
                    depends_on="missing",
                ),
            ),
        ),
        WorkflowDef(
            id="missing-relay",
            title="missing-relay",
            trigger=lambda _: None,
            steps=(
                Step(
                    "one",
                    "file_relief_claim",
                    Bind.any(),
                    "",
                    lambda _: {},
                    relay=Relay(from_step="missing", fields={}),
                ),
            ),
        ),
        WorkflowDef(
            id="unknown-capability",
            title="unknown-capability",
            trigger=lambda _: None,
            steps=(Step("one", "unknown", Bind.any(), "", lambda _: {}),),
        ),
        WorkflowDef(
            id="cycle",
            title="cycle",
            trigger=lambda _: None,
            steps=(
                Step("one", "file_relief_claim", Bind.any(), "", lambda _: {}, "two"),
                Step("two", "file_relief_claim", Bind.any(), "", lambda _: {}, "one"),
            ),
        ),
    ],
)
def test_invalid_workflow_definitions_fail_fast(broken):
    with pytest.raises(ValueError):
        validate(broken)


def test_workflow_declares_its_own_choice_and_user_tasks():
    """허브가 아니라 workflow 가 "사용자에게 물을 것"과 "사용자가 할 일"을 선언한다."""
    assert WORKFLOW.choice == Choice(
        key="fraud_type", question="사기 유형", options=FRAUD_TYPES
    )
    assert WORKFLOW.user_tasks == (
        UserTask(
            kind="police_report",
            title="경찰 신고(112) — 접수번호 입력 필요",
            detail={"contact": "112", "report_number_required": True},
        ),
    )


def test_workflow_without_declarations_is_valid():
    bare = WorkflowDef(
        id="bare",
        title="bare",
        trigger=lambda _: None,
        steps=(Step("one", "file_relief_claim", Bind.any(), "", lambda _: {}),),
    )
    validate(bare)
    assert bare.choice is None
    assert bare.user_tasks == ()


def test_registry_discovers_workflow_modules_in_a_stable_order():
    found = all_workflows()
    assert WORKFLOW in found
    assert [item.id for item in found] == sorted(item.id for item in found)


def test_missing_step_raises_key_error():
    with pytest.raises(KeyError):
        WORKFLOW.step("missing")


def test_payload_leaves_follow_capability_vocab(context):
    for step in WORKFLOW.steps:
        fields = {path for path, _ in minimize.leaves(step.payload(context))}
        assert capabilities.in_vocab(step.capability, fields) == frozenset()


@pytest.mark.parametrize("fraud", FRAUD_TYPES.values())
def test_payload_builders_preserve_choice_and_profile_values(context, fraud):
    ctx = replace(context, choice=fraud)
    relief = build_relief_claim_payload(ctx)
    draft = build_draft_payload(ctx)
    block = build_block_payload(ctx)
    suspend = build_suspend_payload(ctx)

    assert relief["victim_name"] == HOLDER["name"]
    assert relief["damage_transfer"] == {
        "occurred_at": OCCURRED_AT,
        "amount_krw": AMOUNT_KRW,
    }
    assert fraud["statement"] in relief["claim_reason"]
    assert "498만원" in relief["damage_detail"]
    assert draft["transfer"]["account_number"] == "110-2345-678901"
    assert draft["refund_account"]["bank"] == "은행A"
    assert fraud["statement"] in draft["claim_reason"]
    assert block == {
        "name": HOLDER["name"],
        "resident_registration_number": HOLDER["resident_registration_number"],
        "mobile_phone": HOLDER["mobile"],
        "phone": HOLDER["phone"],
        "address": HOLDER["address"],
    }
    assert fraud["statement"] in suspend["request_reason"]


def test_primary_account_must_exist(context):
    broken = replace(context, profile=context.profile | {"primary_account_num": "missing"})
    with pytest.raises(ValueError, match="주계좌"):
        build_draft_payload(broken)


def test_suspend_payload_omits_runtime_relay_fields(context):
    payload = build_suspend_payload(context)
    assert "requester_institution" not in payload
    assert "requester_receipt_number" not in payload
    assert "target_account" not in payload


def test_payload_paths_include_runtime_relay_fields(context):
    paths = payload_paths(WORKFLOW, context)["suspend"]
    assert {
        "requester_institution",
        "requester_receipt_number",
        "target_account.bank",
        "target_account.account_number",
    } <= paths


def test_trigger_builds_a_suspicious_card():
    stored = STORED_PROFILE | {
        "transactions": [
            {
                "trans_type": "02",
                "trans_amt": 650_000,
                "trans_memo": "월세",
                "trans_class": "자동이체",
                "trans_dtime": "20260801100000",
            },
            {
                "trans_type": "02",
                "trans_amt": AMOUNT_KRW,
                "trans_memo": "박지훈",
                "trans_class": "인터넷뱅킹",
                "trans_dtime": "20260823140200",
            },
        ]
    }
    card = detect_fraud_transfer(stored)
    assert card is not None
    assert card["suspicious"] is True
    assert card["transaction"]["amount_krw"] == AMOUNT_KRW


def test_trigger_returns_none_without_an_anomaly():
    stored = STORED_PROFILE | {
        "transactions": [
            {
                "trans_type": "02",
                "trans_amt": 650_000,
                "trans_memo": "월세",
                "trans_class": "자동이체",
                "trans_dtime": "20260801100000",
            }
        ]
    }
    assert detect_fraud_transfer(stored) is None


@pytest.mark.parametrize(
    ("amount", "expected"), [(4_980_000, "498만원"), (4_981_000, "4,981,000원")]
)
def test_format_krw_is_unchanged(amount, expected):
    assert format_krw(amount) == expected


@pytest.mark.parametrize(
    ("name", "expected"), [("", "*"), ("김", "*"), ("김도", "김*"), ("박지훈", "박*훈")]
)
def test_mask_counterparty_is_unchanged(name, expected):
    assert mask_counterparty(name) == expected
