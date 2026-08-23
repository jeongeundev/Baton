"""이상거래 진단(server/orchestrator/diagnosis.py) 검증.

증명 대상은 넷이다.
(1) 허브가 마이데이터 요약만으로 먼저 발견한다 — 합성 프로필에서 4,980,000원 출금이 지목되고
    진단 Work 가 생긴다 ("묻기 전에 발견", PRD 심사자 여정 2).
(2) 결정론 — 같은 프로필을 두 번 진단하면 카드가 글자 하나까지 같다. 심사 시연이 흔들리면 안 된다.
(3) 이상거래가 없으면 없다고 한다 — 지어낸 카드도, Work 도 만들지 않는다.
(4) 거래 상대 원문은 카드·Work·감사 로그 어디에도 남지 않는다.
"""

import json

import httpx
import pytest

from server.orchestrator import audit, diagnosis, profile, work
from server.orchestrator.work import WorkKind, WorkStatus
from server.run import create_root_app

BASE_URL = "http://baton.test"

# 동의 화면이 넘겨주는 인가코드 (모의 발급 — server/mydata/README.md)
DEMO_AUTHORIZATION_CODE = "baton-demo-consent-code"

SESSION_ID = "s-1"

ANOMALY_AMOUNT = 4980000
COUNTERPARTY = "박지훈"  # 합성 데이터의 이상거래 적요 — 원문이 새는지 확인하는 카나리아
USUAL_WITHDRAWAL_MAX = 650000  # 정기 출금 최대(월세)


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


def _signal_ids(card: dict) -> list[str]:
    return [signal["id"] for signal in card["signals"]]


# --- 발견 --------------------------------------------------------------------


async def test_the_synthetic_profile_flags_the_anomalous_transfer(saved):
    result = diagnosis.diagnose(SESSION_ID)

    assert result.card["suspicious"] is True
    assert result.card["transaction"]["amount_krw"] == ANOMALY_AMOUNT
    assert result.card["transaction"]["channel"] == "인터넷뱅킹"
    assert "amount_outlier" in _signal_ids(result.card)
    assert "first_time_counterparty" in _signal_ids(result.card)


async def test_all_four_signals_fire_on_the_demo_scenario(saved):
    """오늘 14:02 · 처음 보는 상대 · 정기 이체가 아닌 채널 · 평소 최대액의 7배."""
    card = diagnosis.diagnose(SESSION_ID).card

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
    card = diagnosis.diagnose(SESSION_ID).card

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


async def test_the_summary_matches_the_demo_script(saved):
    card = diagnosis.diagnose(SESSION_ID).card

    assert card["summary"].startswith("⚠ 이상거래 의심:")
    assert "498만원" in card["summary"]
    assert "오늘 14:02" in card["summary"]  # 기준일은 프로필의 fetched_at 이다


# --- Work 와 감사 로그 --------------------------------------------------------


async def test_a_diagnosed_work_is_created(saved):
    result = diagnosis.diagnose(SESSION_ID)

    assert result.work is not None
    assert result.work.kind is WorkKind.DIAGNOSIS
    assert result.work.status is WorkStatus.DIAGNOSED
    assert result.work.title == result.card["summary"]
    assert result.work.detail == result.card
    assert [item.id for item in work.list_works(SESSION_ID)] == [result.work.id]


async def test_the_diagnosis_is_audited(saved):
    result = diagnosis.diagnose(SESSION_ID)

    events = [
        event
        for event in audit.list_events(session_id=SESSION_ID)
        if event.type == audit.DIAGNOSED
    ]

    assert len(events) == 1
    assert events[0].actor == "hub"
    assert events[0].work_id == result.work.id
    assert events[0].detail["suspicious"] is True
    assert events[0].detail["confidence"] == "high"


# --- 결정론 ------------------------------------------------------------------


async def test_diagnosing_twice_gives_the_same_card(saved):
    """심사 중 두 번 눌러도 같은 화면이어야 한다 — 규칙 기반이라는 사실의 증거."""
    first = diagnosis.diagnose(SESSION_ID).card
    second = diagnosis.diagnose(SESSION_ID).card

    assert first == second


async def test_diagnosing_twice_reuses_one_work_and_one_audit_event(saved):
    first = diagnosis.diagnose(SESSION_ID)
    second = diagnosis.diagnose(SESSION_ID)

    assert second.card == first.card
    assert second.work == first.work
    assert len(
        [item for item in work.list_works(SESSION_ID) if item.kind is WorkKind.DIAGNOSIS]
    ) == 1
    assert len(
        [
            event
            for event in audit.list_events(session_id=SESSION_ID)
            if event.type == audit.DIAGNOSED
        ]
    ) == 1


# --- 이상거래가 없을 때 -------------------------------------------------------


async def test_a_profile_without_the_anomaly_is_not_suspicious(received):
    without_anomaly = received | {
        "transactions": [
            transaction
            for transaction in received["transactions"]
            if transaction["trans_amt"] != ANOMALY_AMOUNT
        ]
    }
    profile.save_profile(SESSION_ID, without_anomaly)

    result = diagnosis.diagnose(SESSION_ID)

    assert result.card["suspicious"] is False
    assert result.card["transaction"] is None
    assert result.card["signals"] == []
    assert result.work is None
    assert work.list_works(SESSION_ID) == []


async def test_a_missing_profile_raises_instead_of_an_empty_card():
    """받지 못한 것을 "이상 없음"으로 답하면 사용자는 진단받았다고 믿는다."""
    with pytest.raises(ValueError):
        diagnosis.diagnose("s-unknown")


# --- 거래 상대 원문은 나가지 않는다 --------------------------------------------


async def test_the_counterparty_name_is_masked_everywhere(saved):
    result = diagnosis.diagnose(SESSION_ID)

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
