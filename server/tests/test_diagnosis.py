"""이상거래 진단(server/orchestrator/diagnosis.py) 검증.

증명 대상은 다섯이다.
(1) 허브가 마이데이터 요약만으로 먼저 발견한다 — 합성 프로필에서 4,980,000원 출금이 지목되고
    진단 Work 가 생긴다 ("묻기 전에 발견", PRD 심사자 여정 2).
(2) 진단은 workflow 중립이다 — 허브는 등록된 workflow 의 trigger 를 전부 돌려 카드를 모으고,
    카드의 공통 4개 키(workflow_id·title·summary·actionable)만 읽는다. 카드 안이 어떻게
    생겼는지는 workflow 소관이다.
(3) 결정론 — 같은 프로필을 두 번 진단하면 카드가 글자 하나까지 같다. 심사 시연이 흔들리면 안 된다.
(4) 이상거래가 없으면 없다고 한다 — 지어낸 카드도, Work 도 만들지 않는다.
(5) 거래 상대 원문은 카드·Work·감사 로그 어디에도 남지 않는다.
"""

import json

import httpx
import pytest

from server.orchestrator import audit, diagnosis, profile, work, workflows
from server.orchestrator.work import WorkKind, WorkStatus
from server.orchestrator.workflows import WorkflowDef
from server.run import create_root_app

BASE_URL = "http://baton.test"

# 동의 화면이 넘겨주는 인가코드 (모의 발급 — server/mydata/README.md)
DEMO_AUTHORIZATION_CODE = "baton-demo-consent-code"

SESSION_ID = "s-1"

ANOMALY_AMOUNT = 4980000
COUNTERPARTY = "박지훈"  # 합성 데이터의 이상거래 적요 — 원문이 새는지 확인하는 카나리아
USUAL_WITHDRAWAL_MAX = 650000  # 정기 출금 최대(월세)

FRAUD = "fraud_emergency"
# 같은 프로필에서 계좌이동도 성립한다 — 진단은 workflow 마다 카드를 하나씩 준다
TRANSFER = "account_transfer"


@pytest.fixture
async def client():
    """마운트된 마이데이터 서버에 실제 HTTP 로 붙는다 (포트는 열지 않는다)."""
    transport = httpx.ASGITransport(app=create_root_app())
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL, timeout=10) as http_client:
        yield http_client


@pytest.fixture
async def received(client) -> dict:
    return await profile.fetch_profile(
        base_url=BASE_URL, authorization_code=DEMO_AUTHORIZATION_CODE, http_client=client
    )


@pytest.fixture
async def saved(received) -> dict:
    profile.save_profile(SESSION_ID, received)
    return received


def _diagnosed(workflow_id: str = FRAUD) -> diagnosis.DiagnosedCard:
    """카드 목록에서 한 workflow 의 것을 집는다 — 진단은 이제 목록을 돌려준다."""
    return next(
        item
        for item in diagnosis.diagnose(SESSION_ID)
        if item.card["workflow_id"] == workflow_id
    )


def _signal_ids(card: dict) -> list[str]:
    return [signal["id"] for signal in card["signals"]]


def _stub_workflow(*, actionable: bool) -> WorkflowDef:
    """진단이 workflow 를 가리지 않는다는 것을 보이기 위한 두 번째 workflow.

    실제 두 번째 workflow(step 3)를 앞당겨 만들지 않고, trigger 와 공통 4개 키만 가진
    최소 선언으로 목록 동작을 증명한다.
    """
    return WorkflowDef(
        id="stub_workflow",
        title="스텁 업무",
        trigger=lambda stored: {
            "title": "스텁 진단",
            "summary": "두 번째 workflow 가 같은 프로필에서 성립했다",
            "actionable": actionable,
        },
        steps=(),
    )


# --- 발견 --------------------------------------------------------------------


async def test_the_synthetic_profile_flags_the_anomalous_transfer(saved):
    card = _diagnosed().card

    assert card["suspicious"] is True
    assert card["transaction"]["amount_krw"] == ANOMALY_AMOUNT
    assert card["transaction"]["channel"] == "인터넷뱅킹"
    assert "amount_outlier" in _signal_ids(card)
    assert "first_time_counterparty" in _signal_ids(card)


async def test_all_four_signals_fire_on_the_demo_scenario(saved):
    """오늘 14:02 · 처음 보는 상대 · 정기 이체가 아닌 채널 · 평소 최대액의 7배."""
    card = _diagnosed().card

    assert _signal_ids(card) == [
        "amount_outlier",
        "first_time_counterparty",
        "non_recurring_channel",
        "same_day",
    ]
    assert card["confidence"] == "high"
    outlier = card["signals"][0]["evidence"]
    assert outlier == {"amount_krw": ANOMALY_AMOUNT, "usual_max_krw": USUAL_WITHDRAWAL_MAX}


async def test_the_baseline_describes_the_usual_pattern(saved):
    card = _diagnosed().card

    # 평소 값은 지목된 1건을 뺀 나머지 출금에서 나온다 — 그래야 "평소"다
    assert card["baseline"]["withdrawal_max_krw"] == USUAL_WITHDRAWAL_MAX
    assert card["baseline"]["reviewed_count"] == len(
        [
            transaction
            for transaction in profile.load_profile(SESSION_ID)["transactions"]
            if transaction["trans_type"] == "02"
        ]
    )
    assert card["baseline"]["period"] == profile.load_profile(SESSION_ID)["period"]


async def test_the_title_and_summary_match_the_demo_script(saved):
    card = _diagnosed().card

    assert card["title"] == "⚠ 이상거래 의심"
    assert "498만원" in card["summary"]
    assert "오늘 14:02" in card["summary"]  # 기준일은 프로필의 fetched_at 이다


# --- workflow 중립 ------------------------------------------------------------


async def test_every_card_carries_the_four_common_keys(saved):
    for item in diagnosis.diagnose(SESSION_ID):
        assert {"workflow_id", "title", "summary", "actionable"} <= item.card.keys()
        assert isinstance(item.card["title"], str)
        assert isinstance(item.card["summary"], str)
        assert isinstance(item.card["actionable"], bool)


async def test_each_triggered_workflow_gets_its_own_card_and_work(saved, monkeypatch):
    """등록 순서가 결과를 좌우하면 안 된다 — 성립한 workflow 마다 카드가 하나씩 나온다."""
    monkeypatch.setattr(
        workflows,
        "all_workflows",
        lambda: [*workflows.WORKFLOWS.values(), _stub_workflow(actionable=True)],
    )

    cards = diagnosis.diagnose(SESSION_ID)

    assert [item.card["workflow_id"] for item in cards] == [TRANSFER, FRAUD, "stub_workflow"]
    assert [item.work.workflow_id for item in cards] == [TRANSFER, FRAUD, "stub_workflow"]
    titles = {item.card["workflow_id"]: item.card["title"] for item in cards}
    assert titles[FRAUD] == "⚠ 이상거래 의심"
    assert titles["stub_workflow"] == "스텁 진단"


async def test_a_card_without_an_action_is_shown_but_creates_no_work(saved, monkeypatch):
    monkeypatch.setattr(
        workflows,
        "all_workflows",
        lambda: [*workflows.WORKFLOWS.values(), _stub_workflow(actionable=False)],
    )

    cards = diagnosis.diagnose(SESSION_ID)

    assert cards[-1].card["workflow_id"] == "stub_workflow"
    assert cards[-1].work is None
    assert [item.workflow_id for item in work.list_works(SESSION_ID)] == [TRANSFER, FRAUD]


# --- Work 와 감사 로그 --------------------------------------------------------


async def test_a_diagnosed_work_is_created(saved):
    result = _diagnosed()

    assert result.work is not None
    assert result.work.kind is WorkKind.DIAGNOSIS
    assert result.work.status is WorkStatus.DIAGNOSED
    assert result.work.workflow_id == FRAUD
    assert result.work.title == result.card["title"]
    assert result.work.detail == result.card
    assert [
        item.id for item in work.list_works(SESSION_ID) if item.workflow_id == FRAUD
    ] == [result.work.id]


async def test_the_diagnosis_audit_reads_only_the_common_card_keys(saved):
    """감사 기록이 카드 내부 모양을 알면 workflow 를 추가할 때마다 허브가 따라 바뀐다."""
    result = _diagnosed()

    events = [
        event
        for event in audit.list_events(session_id=SESSION_ID)
        if event.type == audit.DIAGNOSED and event.detail["workflow_id"] == FRAUD
    ]

    assert len(events) == 1
    assert events[0].actor == "hub"
    assert events[0].work_id == result.work.id
    assert events[0].detail == {
        "workflow_id": FRAUD,
        "title": result.card["title"],
        "summary": result.card["summary"],
        "actionable": True,
    }


# --- 결정론 ------------------------------------------------------------------


async def test_diagnosing_twice_gives_the_same_card(saved):
    """심사 중 두 번 눌러도 같은 화면이어야 한다 — 규칙 기반이라는 사실의 증거."""
    first = _diagnosed().card
    second = _diagnosed().card

    assert first == second


async def test_diagnosing_twice_reuses_one_work_and_one_audit_event(saved):
    first = _diagnosed()
    second = _diagnosed()

    assert second.card == first.card
    assert second.work == first.work
    assert len(
        [
            item
            for item in work.list_works(SESSION_ID)
            if item.kind is WorkKind.DIAGNOSIS and item.workflow_id == FRAUD
        ]
    ) == 1
    assert len(
        [
            event
            for event in audit.list_events(session_id=SESSION_ID)
            if event.type == audit.DIAGNOSED and event.detail["workflow_id"] == FRAUD
        ]
    ) == 1


async def test_a_later_workflow_is_diagnosed_without_redoing_the_earlier_one(
    saved, monkeypatch
):
    """재진입 보호는 세션이 아니라 workflow 단위다 — 뒤늦게 성립한 업무도 진단돼야 한다."""
    first = _diagnosed()
    monkeypatch.setattr(
        workflows,
        "all_workflows",
        lambda: [*workflows.WORKFLOWS.values(), _stub_workflow(actionable=True)],
    )

    cards = diagnosis.diagnose(SESSION_ID)

    assert next(item for item in cards if item.card["workflow_id"] == FRAUD).work == first.work
    assert cards[-1].card["workflow_id"] == "stub_workflow"
    assert len(
        [
            event
            for event in audit.list_events(session_id=SESSION_ID)
            if event.type == audit.DIAGNOSED
        ]
    ) == 3


# --- 이상거래가 없을 때 -------------------------------------------------------


async def test_a_profile_without_the_anomaly_produces_no_card(received):
    """성립한 workflow 가 없으면 빈 목록이다 — 허브가 대신 빈 카드를 지어내지 않는다."""
    # 이상거래도 옮길 자동이체도 없는 프로필 — 성립하는 workflow 가 하나도 없다
    quiet = received | {
        "transactions": [
            transaction
            for transaction in received["transactions"]
            if transaction["trans_amt"] != ANOMALY_AMOUNT
            and transaction["trans_class"] != "자동이체"
        ]
    }
    profile.save_profile(SESSION_ID, quiet)

    assert diagnosis.diagnose(SESSION_ID) == []
    assert work.list_works(SESSION_ID) == []


async def test_a_missing_profile_raises_instead_of_an_empty_card():
    """받지 못한 것을 "이상 없음"으로 답하면 사용자는 진단받았다고 믿는다."""
    with pytest.raises(ValueError):
        diagnosis.diagnose("s-unknown")


# --- 거래 상대 원문은 나가지 않는다 --------------------------------------------


async def test_the_counterparty_name_is_masked_everywhere(saved):
    result = _diagnosed()

    assert result.card["transaction"]["counterparty_masked"] == "박*훈"

    rendered = json.dumps(
        {
            "card": result.card,
            "work": {"title": result.work.title, "detail": result.work.detail},
            "audit": [
                {"type": event.type, "detail": event.detail}
                for event in audit.list_events(session_id=SESSION_ID)
            ],
        },
        ensure_ascii=False,
    )
    assert COUNTERPARTY not in rendered
