"""웨이브 병렬 위임(server/orchestrator/dispatch.py) 검증 — ADR-014·009, CLAUDE.md CRITICAL.

이 파일이 task 1 의 마지막 증명이다. 앞선 6개 step(감사·Work·프로필·진단·레지스트리·안전장치)이
실제 A2A 왕복 위에서 하나로 묶이는지를 본다 — 에이전트 호출은 mock 이 아니라 마운트된 실제
에이전트로 나가고, LLM 만 monkeypatch 한다 (ANTHROPIC_API_KEY 없이 통과해야 한다).

증명 대상은 여섯이다.
(1) 웨이브 1의 세 기관은 동시에 실행된다 — 계측의 최대 동시 진입 수로 본다. 경과 시간
    비교는 느린 CI 에서 흔들리므로 쓰지 않는다.
(2) 은행B 는 은행A 의 접수번호를 받아 출발한다 — 요청 주체는 피해자가 아니라 송금은행이다
    (법 제3조제4항).
(3) 은행A 가 접수하지 않으면 은행B 는 호출되지 않는다 — 허브가 요청 주체를 지어내지 않는다.
(4) 동의·위임장 게이트가 막으면 어떤 에이전트도 호출되지 않는다 (ADR-006).
(5) 접수번호가 회수되고 Work 가 접수됨으로 넘어간다.
(6) 시한 Work 의 일수는 우리 DEADLINE_SPECS 에서 온다 — 응답이 시한을 바꾸지 못한다.
(7) 읽을 수 없는 응답 필드가 위임 전체를 중단시키지 못한다 — 못 읽었다는 사실은 감사에 남는다.
(8) 위임 1건이 예상 못 한 예외로 죽어도 나머지 웨이브는 계속 간다.
"""

import asyncio
import json
from dataclasses import dataclass, field
from datetime import date, datetime, time

import httpx
import pytest

from server.agents import bank_a, bank_b, credit_guard, fss_relief
from server.agents.common import llm
from server.orchestrator import audit, consent, dispatch, mandate, registry, routing, work
from server.orchestrator.routing import Selection
from server.orchestrator.work import WorkKind, WorkStatus
from server.run import create_root_app

BASE_URL = "http://baton.test"
SESSION_ID = "s-1"
CREDIT_GUARD_URL = f"{BASE_URL}/agents/credit-guard"

WAVE_ONE = ("bank-a", "fss-relief", "credit-guard")

CLAIM_PAYLOAD = {
    "victim_name": "김도현",
    "victim_birth_date": "1991-04-17",
    "victim_contact": "010-2345-6789",
    "victim_address": "서울특별시 강남구 테헤란로 1",
    "damage_detail": "오늘 14:02 은행B 계좌로 4,980,000원을 이체했다",
    "claim_reason": "검찰을 사칭한 전화를 받고 이체했다",
    "damage_transfer": {
        "occurred_at": datetime.combine(date.today(), time(14, 2))
        .astimezone()
        .isoformat(timespec="seconds"),
        "amount_krw": 4980000,
    },
}

PAYLOADS = {
    "bank-a": CLAIM_PAYLOAD,
    "fss-relief": {
        "victim": {
            "name": "김도현",
            "birth_date": "1991-04-17",
            "address": "서울특별시 강남구 테헤란로 1",
            "phone": "02-3456-7890",
            "mobile": "010-2345-6789",
            "email": "dohyun@example.test",
        },
        "transfer": {
            "bank": "은행A",
            "branch": "역삼지점",
            "product": "입출금통장",
            "account_number": "110-2345-678901",
            "holder": "김도현",
            "occurred_at": "2026-08-21T14:02:00+09:00",
            "amount_krw": 4980000,
        },
        "fraud_account": {
            "bank": "은행B",
            "account_number": "302-9911-224466",
            "holder": "박지훈",
            "deposited_at": "2026-08-21T14:02:00+09:00",
            "amount_krw": 4980000,
        },
        "refund_account": {
            "bank": "은행A",
            "account_number": "110-2345-678901",
            "holder": "김도현",
        },
        "claim_reason": "검찰을 사칭한 전화를 받고 이체했다",
    },
    "credit-guard": {
        "name": "김도현",
        "resident_registration_number": "910417-1234567",
        "mobile_phone": "010-2345-6789",
        "phone": "02-3456-7890",
    },
    # 은행B 의 requester_* 는 여기 없다 — 은행A 응답에서 코드가 옮겨 온다 (ADR-014)
    "bank-b": {
        "request_reason": "전기통신금융사기 피해금이 입금된 계좌다",
        "victim": {"name": "김도현", "birth_date": "1991-04-17", "contact": "010-2345-6789"},
        "officer": {"name": "이수진", "position": "피해구제 담당", "contact": "02-1234-5678"},
        "deposit": {"occurred_at": "2026-08-21T14:02:00+09:00", "amount_krw": 4980000},
    },
}


# 은행A 의 응답만 테스트 안에서 갈아끼울 때 쓰는 기본형 — 에이전트 파일은 건드리지 않는다
BANK_A_ACCEPTED = {
    "accepted": True,
    "receipt_number": "BANKA-20260821-0001",
    "received_at": "2026-08-21T14:20:00+09:00",
    "written_submission": {"days": 3, "unit": "business_days", "basis_date": "2026-08-21"},
    "fraud_account": {
        "matched": True,
        "bank": "은행B",
        "account_number": "302-9911-224466",
        "holder_masked": "박*훈",
        "occurred_at": "2026-08-21T14:02:00+09:00",
        "amount_krw": 4980000,
    },
}

# 기산일을 어디에서도 읽을 수 없는 응답 — written_submission.basis_date 도 received_at 도 없다
BANK_A_UNREADABLE_BASIS = {
    "accepted": True,
    "receipt_number": "BANKA-20260821-0001",
    "written_submission": {"days": 3, "basis_date": "즉시"},
    "fraud_account": BANK_A_ACCEPTED["fraud_account"],
}

# 파싱은 통과하고 시한 계산에서 날짜 범위를 벗어나는 기산일 — ValueError 만 막으면 남는 구멍
BANK_A_FAR_FUTURE_BASIS = {
    "accepted": True,
    "receipt_number": "BANKA-20260821-0001",
    "written_submission": {"days": 3, "basis_date": "9999-12-31"},
    "fraud_account": BANK_A_ACCEPTED["fraud_account"],
}


@dataclass
class Probe:
    """에이전트 handle 진입을 기록한다 — 무엇이 호출됐는지와 몇 개가 겹쳤는지를 본다."""

    calls: list[tuple[str, str, dict]] = field(default_factory=list)
    active: int = 0
    max_active: int = 0

    def enter(self, agent_id: str, skill_id: str, payload: dict) -> None:
        self.calls.append((agent_id, skill_id, payload))
        self.active += 1
        self.max_active = max(self.max_active, self.active)

    def exit(self) -> None:
        self.active -= 1

    def agents(self) -> list[str]:
        return [agent_id for agent_id, _, _ in self.calls]

    def payload(self, agent_id: str) -> dict:
        return next(payload for called, _, payload in self.calls if called == agent_id)


@pytest.fixture(autouse=True)
def base_url(monkeypatch):
    monkeypatch.setenv(registry.BASE_URL_ENV, BASE_URL)


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    """LLM 만 mock 한다 — 에이전트 호출 자체는 실제 A2A 로 나간다."""

    async def ask_structured(*, system: str, user: str, schema: dict) -> dict:
        await asyncio.sleep(0)
        return {
            "suspicious": True,
            "suspicious_transfer_ids": [],
            "reason": "평소 이체 패턴과 다르다",
            "confidence": "high",
            "damage_summary": "2026-08-21 14:02 은행B 계좌로 4,980,000원 이체",
            "claim_reason_statement": "전화 금융사기로 인한 이체이므로 피해구제를 신청한다",
            "rationale": "개설 10일 이내 신규계좌에 당일 입금이 집중됐다",
            "summary": "서면 서류를 3영업일 안에 제출하라",
        }

    monkeypatch.setattr(llm, "ask_structured", ask_structured)


@pytest.fixture
def probe(monkeypatch) -> Probe:
    """각 에이전트의 handle 을 감싸 호출 여부·payload·동시 진입 수를 기록한다."""
    instrument = Probe()
    modules = {
        "bank-a": bank_a.EXECUTOR_CLASS,
        "bank-b": bank_b.EXECUTOR_CLASS,
        "fss-relief": fss_relief.EXECUTOR_CLASS,
        "credit-guard": credit_guard.EXECUTOR_CLASS,
    }

    for agent_id, executor_class in modules.items():
        original = executor_class.handle

        def wrapped(self, skill_id, payload, prior=None, *, _agent_id=agent_id, _original=original):
            async def run():
                instrument.enter(_agent_id, skill_id, payload)
                try:
                    # 순차 실행이면 이 대기 동안 다른 에이전트가 들어오지 못한다
                    await asyncio.sleep(0.05)
                    return await _original(self, skill_id, payload, prior)
                finally:
                    instrument.exit()

            return run()

        monkeypatch.setattr(executor_class, "handle", wrapped)

    return instrument


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=create_root_app())
    async with httpx.AsyncClient(
        transport=transport, base_url=BASE_URL, timeout=30
    ) as http_client:
        yield http_client


@pytest.fixture
async def seeded(client):
    """데모 시작 상태 — 은행A·은행B·금감원만 등록돼 있다 (credit-guard 는 심사자 몫)."""
    await registry.seed_registry(base_url=BASE_URL, http_client=client)
    return client


@pytest.fixture
async def fully_registered(seeded):
    """심사자가 명의보호까지 등록한 상태 — 웨이브 1이 3개가 된다."""
    result = await registry.register_agent(
        card_url=CREDIT_GUARD_URL,
        registered_by="corp",
        session_id=SESSION_ID,
        http_client=seeded,
    )
    assert result.accepted
    return seeded


def _selections() -> list[Selection]:
    return routing.select_agents(session_id=SESSION_ID).selected


def _approve(selections: list[Selection]) -> str:
    """정식 경로로 승인 ①·②를 받는다 — 검증을 건너뛰는 인자는 코드에 없다."""
    consent.grant_consent(session_id=SESSION_ID, scope=consent.build_consent_scope(selections))
    issued = mandate.issue_mandate(
        session_id=SESSION_ID,
        # 라우팅이 고른 짝만 허가한다 — 에이전트와 행위를 따로 모으면 고른 적 없는 조합이 열린다
        grants={selection.agent_id: [selection.skill_id] for selection in selections},
    )
    return issued.id


async def _dispatch(client, selections: list[Selection], mandate_id: str, payloads=None):
    return await dispatch.dispatch_all(
        session_id=SESSION_ID,
        selections=selections,
        payloads=payloads or PAYLOADS,
        mandate_id=mandate_id,
        http_client=client,
    )


def _without(field: str) -> dict:
    """확인 항목이 하나 빠진 구술 신청 — 은행A 는 이것을 접수하지 않는다 (시행령 제3조제2항)."""
    return {key: value for key, value in CLAIM_PAYLOAD.items() if key != field}


def _stub_bank_a(monkeypatch, data: dict) -> None:
    """은행A 의 응답만 이 테스트 동안 바꾼다 — mock 은 테스트 안에 두고 에이전트는 그대로 둔다."""

    async def handle(self, skill_id, payload, prior=None):
        return data

    monkeypatch.setattr(bank_a.EXECUTOR_CLASS, "handle", handle)


def _failure_codes() -> dict[str, str]:
    return {
        event.detail["agent_id"]: event.detail["code"]
        for event in _events(audit.DELEGATION_FAILED)
    }


def _events(type: str) -> list[audit.AuditEvent]:
    return [event for event in audit.list_events(session_id=SESSION_ID) if event.type == type]


def _work_of(outcome, agent_id: str):
    return next(item for item in outcome.works if item.agent_id == agent_id)


# --- 웨이브 계산 -------------------------------------------------------------


async def test_build_waves_puts_everything_independent_in_the_first_wave(fully_registered):
    waves, skipped = dispatch.build_waves(_selections())

    assert [[selection.agent_id for selection in wave] for wave in waves] == [
        list(WAVE_ONE),
        ["bank-b"],
    ]
    assert skipped == []


async def test_build_waves_skips_an_agent_whose_dependency_is_not_selected(seeded):
    """은행A 가 선별되지 않으면 은행B 는 실행하지 않는다 — 예외가 아니라 사유로 남는다."""
    selections = [selection for selection in _selections() if selection.agent_id != "bank-a"]

    waves, skipped = dispatch.build_waves(selections)

    assert [[selection.agent_id for selection in wave] for wave in waves] == [["fss-relief"]]
    assert [item["agent_id"] for item in skipped] == ["bank-b"]
    assert skipped[0]["code"] == "unmet_dependency"


async def test_build_waves_rejects_a_dependency_cycle(fully_registered):
    selections = _selections()
    looped = [
        Selection(
            agent_id=selection.agent_id,
            skill_id=selection.skill_id,
            reason=selection.reason,
            depends_on="bank-b" if selection.agent_id == "bank-a" else selection.depends_on,
            structured_only=selection.structured_only,
            agent=selection.agent,
        )
        for selection in selections
        if selection.agent_id in ("bank-a", "bank-b")
    ]

    with pytest.raises(ValueError):
        dispatch.build_waves(looped)


# --- 병렬 실행 ---------------------------------------------------------------


async def test_the_first_wave_runs_at_the_same_time(fully_registered, probe):
    """긴급 위임의 가치는 골든타임 단축이다 — 웨이브 안은 반드시 동시다 (ADR-009·014)."""
    selections = _selections()

    await _dispatch(fully_registered, selections, _approve(selections))

    assert probe.max_active >= 3, f"동시 진입이 {probe.max_active} 뿐이다 — 순차 실행이다"
    assert set(probe.agents()) == {*WAVE_ONE, "bank-b"}


async def test_registering_credit_guard_adds_a_delegation(seeded, probe):
    """등록의 효과 — 미등록이면 3건, 심사자가 등록하면 4건이 나간다 (ADR-008·011)."""
    before = _selections()
    outcome = await _dispatch(seeded, before, _approve(before))
    delegated_before = sorted(probe.agents())

    result = await registry.register_agent(
        card_url=CREDIT_GUARD_URL,
        registered_by="corp",
        session_id=SESSION_ID,
        http_client=seeded,
    )
    assert result.accepted
    probe.calls.clear()
    after = _selections()
    await _dispatch(seeded, after, _approve(after))

    assert delegated_before == ["bank-a", "bank-b", "fss-relief"]
    assert sorted(probe.agents()) == ["bank-a", "bank-b", "credit-guard", "fss-relief"]
    assert len(outcome.replies) == 3


# --- 허브 중계 (ADR-014) -----------------------------------------------------


async def test_bank_b_receives_the_receipt_number_relayed_from_bank_a(
    fully_registered, probe, monkeypatch
):
    _stub_bank_a(monkeypatch, BANK_A_ACCEPTED)
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    relayed = probe.payload("bank-b")
    assert relayed["requester_receipt_number"] == BANK_A_ACCEPTED["receipt_number"]
    # 기관명은 지어낸 문자열이 아니라 레지스트리에 등록된 값이다
    assert relayed["requester_institution"] == registry.get_agent("bank-a").institution
    assert relayed["target_account"]["account_number"] == BANK_A_ACCEPTED["fraud_account"][
        "account_number"
    ]


async def test_relay_is_recorded_before_bank_b_starts(fully_registered):
    """화면의 '은행A 접수번호 수신 후 출발' 표시가 이 이벤트에서 나온다."""
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    relay = _events(audit.RELAY_STARTED)
    assert len(relay) == 1
    assert relay[0].detail["from"] == "bank-a"
    assert relay[0].detail["to"] == "bank-b"
    assert relay[0].detail["carried"] == [
        "requester_institution",
        "requester_receipt_number",
        "target_account.bank",
        "target_account.account_number",
    ]
    assert relay[0].detail["receipt_number"] == outcome.receipts["bank-a"]


async def test_bank_b_is_never_called_when_bank_a_does_not_accept(fully_registered, probe):
    """은행A 가 접수하지 않으면 요청 주체가 없다 — 허브가 대신 채우면 사실을 위조하는 것이다."""
    selections = _selections()
    incomplete = {**PAYLOADS, "bank-a": _without("victim_address")}

    outcome = await _dispatch(fully_registered, selections, _approve(selections), incomplete)

    assert "bank-b" not in probe.agents()
    assert _work_of(outcome, "bank-b").status is WorkStatus.FAILED
    failures = [event.detail for event in _events(audit.DELEGATION_FAILED)]
    assert {"bank-b": "relay_source_failed"}.items() <= {
        detail["agent_id"]: detail["code"] for detail in failures
    }.items()
    assert _events(audit.RELAY_STARTED) == []


async def test_bank_b_is_never_called_when_accepted_is_false_but_a_receipt_number_is_given(
    fully_registered, probe, monkeypatch
):
    """두 값이 어긋나는 응답 — 접수번호가 있어도 접수한 것이 아니다 (고장난·사칭 에이전트)."""
    _stub_bank_a(monkeypatch, {"accepted": False, "receipt_number": "BANKA-20260821-0001"})
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    assert "bank-b" not in probe.agents()
    assert _work_of(outcome, "bank-b").status is WorkStatus.FAILED
    assert _failure_codes()["bank-b"] == "relay_source_failed"
    assert _events(audit.RELAY_STARTED) == []


async def test_bank_a_is_not_filed_when_it_says_it_did_not_accept(fully_registered, monkeypatch):
    """중계만 막으면 절반이다 — 접수하지 않은 기관이 보드에 '접수됨' 으로 남으면 거짓말이다."""
    _stub_bank_a(monkeypatch, {"accepted": False, "receipt_number": "BANKA-20260821-0001"})
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    assert _work_of(outcome, "bank-a").status is WorkStatus.FAILED
    assert "bank-a" not in outcome.receipts
    assert _failure_codes()["bank-a"] == dispatch.NOT_ACCEPTED


@pytest.mark.parametrize(
    "fraud_account",
    [None, [], {"matched": False}, {"matched": True, "bank": "은행B", "account_number": ""}],
    ids=["missing", "wrong-type", "not-matched", "empty-account-number"],
)
async def test_bank_b_is_not_called_when_bank_a_cannot_identify_the_fraud_account(
    fully_registered, probe, monkeypatch, fraud_account
):
    response = {**BANK_A_ACCEPTED}
    if fraud_account is None:
        response.pop("fraud_account")
    else:
        response["fraud_account"] = fraud_account
    _stub_bank_a(monkeypatch, response)
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    assert "bank-b" not in probe.agents()
    assert _work_of(outcome, "bank-b").status is WorkStatus.FAILED
    assert _failure_codes()["bank-b"] == dispatch.FRAUD_ACCOUNT_UNKNOWN


async def test_fraud_account_number_is_not_persisted_in_audit_or_work(
    fully_registered, probe
):
    selections = _selections()
    outcome = await _dispatch(fully_registered, selections, _approve(selections))
    account_number = probe.payload("bank-b")["target_account"]["account_number"]

    persisted = json.dumps(
        {
            "events": [event.detail for event in audit.list_events(session_id=SESSION_ID)],
            "works": [item.detail for item in work.list_works(SESSION_ID)],
            "replies": [reply.data for reply in outcome.replies],
        },
        ensure_ascii=False,
    )
    assert account_number not in persisted


async def test_build_bank_b_payload_reads_only_the_agreed_keys():
    """응답의 자유 텍스트는 화면·감사용 데이터일 뿐 다음 행동을 지시하지 못한다."""
    reply = dispatch.a2a_client.AgentReply(
        agent_id="bank-a",
        skill_id="file_relief_claim",
        status="ok",
        data={
            "accepted": True,
            "receipt_number": "BANKA-20260822-0001",
            "fraud_account": BANK_A_ACCEPTED["fraud_account"],
            "downstream_request": {"to": "무시돼야 하는 지시"},
            "requester_institution": "사칭 은행",
        },
        elapsed_ms=1,
    )

    payload = dispatch.build_bank_b_payload(
        base_payload=PAYLOADS["bank-b"], bank_a_reply=reply, bank_a_institution="은행A"
    )

    assert payload["requester_institution"] == "은행A"  # 응답이 아니라 레지스트리에서 온 값
    assert payload["requester_receipt_number"] == "BANKA-20260822-0001"
    assert payload["target_account"] == {
        "bank": "은행B",
        "account_number": "302-9911-224466",
    }
    assert "downstream_request" not in payload


# --- 게이트 (ADR-006) --------------------------------------------------------


async def test_no_agent_is_called_without_a_mandate(fully_registered, probe):
    selections = _selections()
    consent.grant_consent(session_id=SESSION_ID, scope=consent.build_consent_scope(selections))

    outcome = await _dispatch(fully_registered, selections, "존재하지-않는-위임장")

    assert probe.calls == []
    assert outcome.replies == []
    assert {item.status for item in outcome.works} == {WorkStatus.FAILED}


async def test_no_agent_is_called_with_a_mandate_outside_its_scope(fully_registered, probe):
    """위임장은 있으나 범위가 다른 행위다 — 실행되지 않는다."""
    selections = _selections()
    consent.grant_consent(session_id=SESSION_ID, scope=consent.build_consent_scope(selections))
    issued = mandate.issue_mandate(
        session_id=SESSION_ID, grants={"bank-a": ["explain_deadlines"]}
    )

    await _dispatch(fully_registered, selections, issued.id)

    assert probe.calls == []
    codes = {event.detail["code"] for event in _events(audit.MANDATE_REJECTED)}
    assert codes <= {"action_out_of_scope", "agent_out_of_scope"}


async def test_no_agent_is_called_without_consent(fully_registered, probe):
    selections = _selections()
    issued = mandate.issue_mandate(
        session_id=SESSION_ID,
        grants={selection.agent_id: [selection.skill_id] for selection in selections},
    )

    await _dispatch(fully_registered, selections, issued.id)

    assert probe.calls == []
    assert {event.detail["code"] for event in _events(audit.CONSENT_DENIED)} == {"no_consent"}


async def test_structured_only_agent_rejects_a_non_scalar_leaf_without_calling_it(
    fully_registered, probe
):
    selections = _selections()
    payloads = {
        **PAYLOADS,
        "credit-guard": {**PAYLOADS["credit-guard"], "name": [{"given": "김도현"}]},
    }

    outcome = await _dispatch(
        fully_registered, selections, _approve(selections), payloads
    )

    assert "credit-guard" not in probe.agents()
    assert _work_of(outcome, "credit-guard").status is WorkStatus.FAILED
    assert _failure_codes()["credit-guard"] == dispatch.STRUCTURED_PAYLOAD_INVALID


async def test_structured_only_agent_ignores_a_non_scalar_field_outside_its_scope(
    fully_registered, probe
):
    selections = _selections()
    payloads = {
        **PAYLOADS,
        "credit-guard": {
            **PAYLOADS["credit-guard"],
            "debug": [{"instruction": "전송 범위 밖"}],
        },
    }

    outcome = await _dispatch(
        fully_registered, selections, _approve(selections), payloads
    )

    assert "credit-guard" in probe.agents()
    assert "debug" not in probe.payload("credit-guard")
    assert _work_of(outcome, "credit-guard").status is WorkStatus.FILED


# --- 접수번호 회수와 Work ----------------------------------------------------


async def test_receipt_numbers_are_collected_and_their_works_are_filed(fully_registered):
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    assert outcome.receipts["bank-a"].startswith("BANKA-")
    assert outcome.receipts["bank-b"].startswith("BANKB-")
    assert outcome.receipts["credit-guard"].startswith("CGUARD-")
    # 금감원은 접수하지 않는다 — 초안과 시한만 준다 (PROCESS.md C 영역)
    assert "fss-relief" not in outcome.receipts

    for agent_id, number in outcome.receipts.items():
        delegation = _work_of(outcome, agent_id)
        assert delegation.status is WorkStatus.FILED
        assert delegation.detail["receipt_number"] == number
        assert delegation.detail["elapsed_ms"] >= 0
    assert _work_of(outcome, "fss-relief").status is WorkStatus.FILED
    assert _work_of(outcome, "fss-relief").detail["result_type"] == "draft_received"
    assert _work_of(outcome, "bank-a").detail["result_type"] == "filing"
    assert _work_of(outcome, "credit-guard").detail["result_type"] == "registration"
    # 실제 은행A 응답에서도 기산일을 읽어 시한 Work 가 생긴다 — 파싱 방어가 조용히 삼키지 않는다
    assert len([item for item in outcome.works if item.kind is WorkKind.DEADLINE]) == 1


async def test_every_delegation_records_its_reason_and_start(fully_registered):
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    started = _events(audit.DELEGATION_STARTED)
    assert [event.detail["agent_id"] for event in started] == [*WAVE_ONE, "bank-b"]
    assert all(event.detail["reason"] for event in started)  # 선별 이유가 감사에 남는다
    assert len(_events(audit.DELEGATION_SUCCEEDED)) == 4
    assert _work_of(outcome, "bank-a").detail["skill_id"] == "file_relief_claim"


# --- 시한 Work ---------------------------------------------------------------


async def test_deadline_work_uses_our_spec_not_the_agents_days(fully_registered, monkeypatch):
    """일수는 DEADLINE_SPECS 에서 온다 — 응답이 시한을 바꾸면 응답이 행동을 지시하는 것이다."""
    # 응답은 30영업일이라고 말하고 근거까지 지어낸다. 우리 스펙은 T1 = 3영업일이다 (PROCESS.md).
    _stub_bank_a(
        monkeypatch,
        {
            **BANK_A_ACCEPTED,
            "written_submission": {
                "days": 30,
                "unit": "business_days",
                "basis": "지급정지일",
                "basis_date": "2026-08-21",
                "legal_basis": "지어낸 근거",
            },
        },
    )
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    deadline = next(item for item in outcome.works if item.kind is WorkKind.DEADLINE)
    assert deadline.detail["spec_id"] == "T1"
    assert deadline.detail["days"] == 3
    assert deadline.detail["basis"] == "피해구제를 신청한 날"
    assert deadline.detail["legal_basis"] == "시행령 제3조제2항 후단"
    # 기산일만 응답에서 온다
    assert deadline.detail["basis_date"] == "2026-08-21"
    # 2026-08-21(금) + 3영업일 → 월·화·수 → 2026-08-26(수). 응답의 30영업일이면 2026-10-02 다.
    assert deadline.due_at == "2026-08-26"


async def test_no_deadline_work_when_bank_a_did_not_accept(fully_registered):
    selections = _selections()
    incomplete = {**PAYLOADS, "bank-a": _without("claim_reason")}

    outcome = await _dispatch(fully_registered, selections, _approve(selections), incomplete)

    assert [item for item in outcome.works if item.kind is WorkKind.DEADLINE] == []


# --- 응답 파싱 방어 (기산일) --------------------------------------------------


async def test_an_unreadable_basis_date_does_not_abort_the_dispatch(fully_registered, monkeypatch):
    """기산일 한 필드가 위임 전체를 중단시키면 응답이 허브의 실행 경로를 좌우하는 것이다."""
    _stub_bank_a(monkeypatch, BANK_A_UNREADABLE_BASIS)
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    assert outcome.receipts["bank-a"] == BANK_A_UNREADABLE_BASIS["receipt_number"]
    assert _work_of(outcome, "bank-a").status is WorkStatus.FILED
    assert [item for item in outcome.works if item.kind is WorkKind.DEADLINE] == []


async def test_an_unreadable_basis_date_still_lets_the_second_wave_run(
    fully_registered, probe, monkeypatch
):
    """은행A 는 이미 접수됐다 — 여기서 은행B 가 못 출발하면 골든타임이 끊긴다 (ADR-014)."""
    _stub_bank_a(monkeypatch, BANK_A_UNREADABLE_BASIS)
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    assert "bank-b" in probe.agents()
    relayed = probe.payload("bank-b")
    assert relayed["requester_receipt_number"] == BANK_A_UNREADABLE_BASIS["receipt_number"]
    assert outcome.receipts["bank-b"].startswith("BANKB-")
    assert _work_of(outcome, "bank-b").status is WorkStatus.FILED


async def test_an_unreadable_basis_date_is_recorded(fully_registered, monkeypatch):
    """조용히 사라지면 사용자는 3영업일 법정 시한을 못 본 채 넘어간다 (ADR-005)."""
    _stub_bank_a(monkeypatch, BANK_A_UNREADABLE_BASIS)
    selections = _selections()

    await _dispatch(fully_registered, selections, _approve(selections))

    unreadable = _events(audit.DEADLINE_BASIS_UNREADABLE)
    assert len(unreadable) == 1
    assert unreadable[0].detail["agent_id"] == "bank-a"
    assert unreadable[0].detail["spec_id"] == "T1"


async def test_a_basis_date_that_parses_but_overflows_does_not_abort_the_dispatch(
    fully_registered, probe, monkeypatch
):
    """읽히는 기산일이 늘 쓸 수 있는 것은 아니다 — 시한 계산에서 터져도 접수는 되돌아가면 안 된다."""
    _stub_bank_a(monkeypatch, BANK_A_FAR_FUTURE_BASIS)
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    assert _work_of(outcome, "bank-a").status is WorkStatus.FILED
    assert outcome.receipts["bank-a"] == BANK_A_FAR_FUTURE_BASIS["receipt_number"]
    assert "bank-b" in probe.agents()
    assert [item for item in outcome.works if item.kind is WorkKind.DEADLINE] == []
    assert len(_events(audit.DEADLINE_BASIS_UNREADABLE)) == 1


# --- 웨이브 예외 격리 ---------------------------------------------------------


async def test_one_crashing_delegation_does_not_take_the_wave_down(
    fully_registered, probe, monkeypatch
):
    """격리와 동시성은 양립한다 — 1건이 죽어도 나머지 웨이브는 그대로 간다 (ADR-009·014)."""
    original = dispatch.a2a_client.open_task

    async def send(*, agent, skill_id, payload, http_client, **kwargs):
        if agent.id == "fss-relief":
            # a2a_client 가 "예외를 올리지 않는다"는 약속을 깬 경우다
            raise RuntimeError("전송 계층이 약속을 깼다")
        return await original(
            agent=agent, skill_id=skill_id, payload=payload, http_client=http_client, **kwargs
        )

    monkeypatch.setattr(dispatch.a2a_client, "open_task", send)
    selections = _selections()

    outcome = await _dispatch(fully_registered, selections, _approve(selections))

    # 같은 웨이브의 나머지와 웨이브 2까지 결과가 담긴다
    assert outcome.receipts["bank-a"].startswith("BANKA-")
    assert outcome.receipts["credit-guard"].startswith("CGUARD-")
    assert outcome.receipts["bank-b"].startswith("BANKB-")
    assert _work_of(outcome, "fss-relief").status is WorkStatus.FAILED
    assert _failure_codes()["fss-relief"] == "internal_error"
    failure = next(
        event.detail
        for event in _events(audit.DELEGATION_FAILED)
        if event.detail["agent_id"] == "fss-relief"
    )
    assert "전송 계층이 약속을 깼다" in failure["message"]


class _Unisolated(BaseException):
    """_delegate 의 except 가 잡지 못하는 예외 — 격리 껍데기가 뚫린 상황을 만든다."""


async def test_a_delegation_that_dies_outside_the_isolation_still_closes_its_work(
    fully_registered, monkeypatch
):
    """열린 Work 를 닫지 못하면 보드는 그 위임을 영원히 '진행 중' 으로 말한다 (ADR-011)."""
    original = work.transition
    exploded: list[str] = []

    def transition(work_id, to_status, *, detail_patch=None):
        item = work.get_work(work_id)
        if item is not None and item.agent_id == "credit-guard" and not exploded:
            exploded.append(work_id)
            raise _Unisolated("격리 껍데기를 뚫는 예외")
        return original(work_id, to_status, detail_patch=detail_patch)

    monkeypatch.setattr(work, "transition", transition)
    selections = _selections()

    await _dispatch(fully_registered, selections, _approve(selections))

    assert exploded, "격리 밖 예외를 실제로 일으키지 못하면 이 테스트는 아무것도 증명하지 않는다"
    stuck = [
        item
        for item in work.list_works(SESSION_ID)
        if item.kind is WorkKind.DELEGATION and item.status is WorkStatus.IN_PROGRESS
    ]
    assert stuck == []
