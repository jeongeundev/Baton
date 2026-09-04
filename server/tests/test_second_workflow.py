"""두 번째 workflow(계좌이동)로 ADR-015 의 합격선을 검증한다.

ADR-015 는 "workflow 파일과 에이전트 스킬·정책 추가만으로 다른 기관 조합이 발견·실행되고
`server/orchestrator/` 나머지 diff 가 0"을 검증 기준으로 삼았다. 저장소 이력(diff 0)은 이 task 의
AC 커맨드가 확인하고, 이 파일은 **행동** 세 가지를 확인한다
(`docs/AGENT_NETWORK_DESIGN.md` §4 의 1~3):

(1) 같은 프로필 하나에서 두 workflow 의 진단 카드가 각각 나온다 — 순서는 실행마다 같다.
(2) 같은 세션에서 두 workflow 가 서로 다른 (step -> capability) 조합으로 발견된다.
(3) 그 조합으로 A2A task 가 열리고 완료된다 — 선택지 없이 동의가 성립하고, 은행B 가 받은
    요청 주체·접수번호는 허브가 지어낸 값이 아니라 은행A 의 실제 응답에서 왔다.

§4 의 (4) "기존 테스트가 수정 없이 통과한다"는 별도 테스트를 쓰지 않는다 — `pytest -q` 자체가 그
검증이다. 여정 픽스처와 헬퍼는 test_journey 에서 그대로 가져온다.

마지막 테스트는 발견한 한계를 못박는다: 한 세션은 workflow 를 하나만 실행할 수 있다. 이 step 은
그 한계를 고치지 않는다 — 다중 동시 진행은 승인 횟수와 위임장 범위를 다시 설계해야 하는 별개의
결정이다(ADR-006).
"""

import asyncio
import json

import pytest

from server.orchestrator import discovery, registry, workflows
from server.orchestrator.db import connect

# client 는 pytest 픽스처다 — 이 모듈 이름공간에 있어야 테스트가 주입받는다
from server.tests.test_journey import _start_and_diagnose, client  # noqa: F401

WORKFLOW_ID = "account_transfer"
FRAUD_TYPE = "prosecutor_impersonation"

# server/agents/bank_a/data/autopay.json 안에만 있어야 하는 값들 (ADR-004).
# 허브를 지나 은행B 로 흘러나가면 데이터 이원화 주장이 무너진다.
BANK_A_ONLY_DETAILS = [
    "행복주택관리",
    "999-1122-334455",
    "RE-2019-114",
    "통신사K",
    "888-2233-445566",
    "카드사S",
    "777-3344-556677",
]


def _delegation_rows(session_id: str) -> dict[str, dict]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM delegations WHERE session_id=? AND workflow_id=?",
            (session_id, WORKFLOW_ID),
        ).fetchall()
    return {row["step_id"]: dict(row) for row in rows}


async def _approve_and_dispatch(client, session_id, *, workflow_id, body, expected_steps):
    """동의 → 위임장 → advance 를 끝까지 돌리고 그 workflow 의 위임 Work 를 돌려준다."""
    approved = await client.post(
        f"/sessions/{session_id}/consent?workflow_id={workflow_id}", json=body
    )
    assert approved.status_code == 201
    issued = await client.post(f"/sessions/{session_id}/mandate")
    assert issued.status_code == 201
    dispatched = await client.post(f"/sessions/{session_id}/dispatch")
    assert dispatched.status_code == 202

    for _ in range(200):
        works = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
        delegations = [
            item
            for item in works
            if item["kind"] == "delegation" and item["workflow_id"] == workflow_id
        ]
        if len(delegations) == expected_steps and all(
            item["status"] != "in_progress" for item in delegations
        ):
            return approved.json(), issued.json(), delegations
        await asyncio.sleep(0.01)
    pytest.fail(f"{workflow_id} 위임 실행이 끝나지 않았다")


async def test_one_profile_diagnoses_both_workflows(client):
    """(1) 프로필 하나에서 두 workflow 의 카드가 각각 나온다."""
    session_id = await _start_and_diagnose(client)
    cards = (await client.get(f"/sessions/{session_id}/diagnosis")).json()["cards"]

    workflow_ids = [item["card"]["workflow_id"] for item in cards]
    assert workflow_ids == ["account_transfer", "fraud_emergency"]
    assert len(set(workflow_ids)) == len(workflow_ids)
    for item in cards:
        assert item["card"]["title"]
        assert item["card"]["summary"]
        assert item["card"]["actionable"] is True
        assert item["work"]["workflow_id"] == item["card"]["workflow_id"]

    # 카드 순서는 실행마다 같다 — 다른 세션에서 trigger 를 다시 돌려도 흔들리지 않는다
    other = await _start_and_diagnose(client)
    again = (await client.get(f"/sessions/{other}/diagnosis")).json()["cards"]
    assert [item["card"]["workflow_id"] for item in again] == workflow_ids

    transfer = next(
        item["card"] for item in cards if item["card"]["workflow_id"] == WORKFLOW_ID
    )
    assert transfer["count"] >= 2
    assert transfer["source_account"]["bank"] == "은행A"


async def test_two_workflows_resolve_to_different_capability_combinations(client):
    """(2) 같은 세션에서 두 workflow 가 다른 (step → capability) 조합으로 발견된다."""
    session_id = await _start_and_diagnose(client)

    transfer = discovery.resolve(workflows.get(WORKFLOW_ID), session_id=session_id)
    fraud = discovery.resolve(workflows.get("fraud_emergency"), session_id=session_id)

    transfer_combo = {
        item.step.id: (item.agent.id, item.step.capability) for item in transfer.resolved
    }
    assert transfer_combo == {
        # 자동이체가 걸린 계좌의 은행 — 프로필 기관에서 확정된다
        "terminate": ("bank-a", "transfer_out_autopay"),
        # transfer_in_autopay 를 광고하는 인증 기관
        "register": ("bank-b", "transfer_in_autopay"),
    }
    assert not transfer.pending and not transfer.skipped

    fraud_combo = {
        item.step.id: (item.agent.id, item.step.capability) for item in fraud.resolved
    }
    # "다른 기관 조합"의 내용 — step 도 capability 도 겹치지 않는다
    assert set(transfer_combo) & set(fraud_combo) == set()
    assert {capability for _, capability in transfer_combo.values()}.isdisjoint(
        {capability for _, capability in fraud_combo.values()}
    )
    # 같은 기관이 workflow 마다 다른 능력으로 참여한다 — 이름이 아니라 capability 로 찾기 때문이다
    assert fraud_combo["relief_claim"] == ("bank-a", "file_relief_claim")
    assert transfer_combo["terminate"][0] == fraud_combo["relief_claim"][0]

    bank_a = registry.get_agent("bank-a", session_id=session_id)
    assert bank_a.policy.declares("transfer_out_autopay")
    assert bank_a.policy.declares("file_relief_claim")


async def test_account_transfer_journey_opens_and_completes_a2a_tasks(client):
    """(3) 그 조합으로 A2A task 가 열리고 완료된다."""
    session_id = await _start_and_diagnose(client)

    card = (
        await client.get(
            f"/sessions/{session_id}/consent-card?workflow_id={WORKFLOW_ID}"
        )
    ).json()
    # account_transfer 는 Choice 를 선언하지 않는다 — 사용자에게 물을 것이 없다
    assert card["choice"] is None
    assert {item["step_id"] for item in card["steps"]} == {"terminate", "register"}
    assert all(item["binding"] == "resolved" for item in card["steps"])
    for item in card["steps"]:
        agent = registry.get_agent(item["agent_id"], session_id=session_id)
        assert set(item["fields"]) == set(agent.policy.requires(item["capability"]))

    # 선택지 값을 넣지 않아도 동의가 성립한다
    granted, issued, delegations = await _approve_and_dispatch(
        client, session_id, workflow_id=WORKFLOW_ID, body={}, expected_steps=2
    )
    assert granted["choice"] is None
    assert granted["scope"]["workflow_id"] == WORKFLOW_ID
    assert issued["grants"] == {
        "terminate": "transfer_out_autopay",
        "register": "transfer_in_autopay",
    }

    by_step = {item["detail"]["step_id"]: item for item in delegations}
    assert all(item["status"] == "filed" for item in delegations), [
        (item["agent_id"], item["status"], item["detail"]) for item in delegations
    ]
    # 웨이브는 workflow 가 선언한 의존대로 나뉜다
    assert by_step["terminate"]["detail"]["wave"] == 0
    assert by_step["register"]["detail"]["wave"] == 1
    assert by_step["terminate"]["agent_id"] == "bank-a"
    assert by_step["register"]["agent_id"] == "bank-b"
    assert by_step["terminate"]["detail"]["receipt_number"]
    assert by_step["register"]["detail"]["result_type"] == "registration"

    rows = _delegation_rows(session_id)
    assert set(rows) == {"terminate", "register"}
    assert all(
        row["state"] == "completed" and row["a2a_task_id"] for row in rows.values()
    )

    replies = {step_id: json.loads(row["reply"]) for step_id, row in rows.items()}
    # 은행B 가 되돌려준 요청 주체·접수번호는 은행A 의 실제 응답에서 왔다 —
    # 허브가 지어낸 값이면 접수번호가 은행A 가 채번한 것과 같을 수 없다
    assert replies["register"]["requester"] == {
        "institution": "은행A",
        "receipt_number": replies["terminate"]["receipt_number"],
    }
    assert (
        replies["register"]["registered_count"]
        == replies["terminate"]["autopay_summary"]["count"]
    )

    # 접수로 끝나지 않는다 — 은행A 에서 실제로 사라지고 은행B 가 실제로 갖게 된다.
    # 이 두 줄이 "에이전트가 일을 했다"와 "했다고 답했다"를 가른다.
    assert replies["terminate"]["remaining_count"] == 0
    assert replies["register"]["autopay_total"] == 1

    # 그 사실이 Work 에 남아 화면까지 간다 — 라벨도 서버가 준다
    works = (await client.get(f"/sessions/{session_id}/works")).json()["items"]
    outcomes = {
        item["agent_id"]: item["detail"].get("outcome")
        for item in works
        if item["kind"] == "delegation"
    }
    assert {"label": "해지 후 이 계좌에 남은 자동이체", "value": 0} in outcomes["bank-a"]
    assert {"label": "이 은행이 보유하게 된 자동이체", "value": 1} in outcomes["bank-b"]

    # 자동이체 개별 상세(수취인·수취계좌·납부자번호)는 은행A 안에 남는다 — 은행B 로 나간 것은
    # 신청인 확인 항목과 스칼라 요약뿐이다
    sent = set(json.loads(rows["register"]["sent_fields"]))
    assert sent == {
        "requester_institution",
        "requester_receipt_number",
        "applicant_name",
        "applicant_birth_date",
        "applicant_contact",
        "autopay_summary.count",
        "autopay_summary.monthly_total_krw",
    }
    bank_b = registry.get_agent("bank-b", session_id=session_id)
    assert sent <= bank_b.policy.requires("transfer_in_autopay") | bank_b.policy.optional(
        "transfer_in_autopay"
    )
    stored = json.dumps(rows, ensure_ascii=False, default=str)
    for detail in BANK_A_ONLY_DETAILS:
        assert detail not in stored


async def test_one_session_runs_only_one_workflow(client):
    """한 세션에서 두 workflow 를 진행할 수 없다는 현재 한계를 못박는다.

    두 겹으로 막힌다. (a) `consent.grant_consent` 가 세션의 이전 동의를 철회하므로(활성 동의 1개,
    ADR-006) 두 번째 동의를 받는 순간 앞 workflow 의 위임 근거가 사라진다. (b) 실행이 끝난 세션은
    `session.acquire_execution` 이 다시 잡히지 않아 두 번째 dispatch 가 409 다.

    이 step 은 이것을 고치지 않는다 — 동의 모델 변경은 승인 횟수와 위임장 범위를 다시 설계해야
    하는 별개의 결정이다.
    """
    session_id = await _start_and_diagnose(client)
    await _approve_and_dispatch(
        client, session_id, workflow_id=WORKFLOW_ID, body={}, expected_steps=2
    )

    # (a) 두 번째 동의는 성립하지만 활성 동의는 나중 것 하나뿐이다
    approved = await client.post(
        f"/sessions/{session_id}/consent?workflow_id=fraud_emergency",
        json={"choice": FRAUD_TYPE},
    )
    assert approved.status_code == 201
    issued = await client.post(f"/sessions/{session_id}/mandate")
    assert set(issued.json()["grants"]) & {"terminate", "register"} == set()

    # (b) 실행이 끝난 세션은 두 번째 workflow 를 디스패치할 수 없다
    second = await client.post(f"/sessions/{session_id}/dispatch")
    assert second.status_code == 409
    assert second.json()["code"] == "execution_already_started"
    assert not [
        item
        for item in (await client.get(f"/sessions/{session_id}/works")).json()["items"]
        if item["kind"] == "delegation" and item["workflow_id"] == "fraud_emergency"
    ]
