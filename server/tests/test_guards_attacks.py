"""공격 시나리오 차단 — 이 파일이 ADR-006 주장의 증거다.

"동의 없이 위임 없음, 위임장 없이 실행 없음, 범위 밖 필드는 나가지 않음"은 LLM 의 판단이
아니라 코드가 강제한다 (CLAUDE.md CRITICAL). 강제되는지는 우회를 시도해 봐야만 알 수 있으므로,
여기 있는 각 테스트는 하나의 우회 시도이고 이름이 곧 막은 것의 이름이다.

검증을 건너뛰는 인자(skip_consent 따위)는 코드에 없다 — 테스트도 정식 경로로만 동의·위임장을
만든다.
"""

import json

import pytest

from server.orchestrator import audit, consent, mandate, minimize
from server.orchestrator.consent import ConsentError
from server.orchestrator.db import connect, now
from server.orchestrator.mandate import MandateError
from server.orchestrator.policy import AgentPolicy
from server.orchestrator.registry import RegisteredAgent
from server.orchestrator.routing import Selection

SESSION_ID = "s-1"
OTHER_SESSION_ID = "s-2"
GRANTS = {"bank-a": ["file_relief_claim"], "fss-relief": ["draft_relief_application"]}

# 주민등록번호는 credit-guard 범위에만 있다 — 은행A 로 가는 payload 에 끼워 넣어 본다
INJECTED_RRN = "910417-1234567"

CLAIM_PAYLOAD = {
    "victim_name": "김도현",
    "victim_birth_date": "1991-04-17",
    "victim_contact": "010-2345-6789",
    "victim_address": "서울시 마포구 …",
    "damage_detail": "2026-08-21 14:02 498만원 이체",
    "claim_reason": "전기통신금융사기 피해다",
}


def _consent_scope(*agent_ids: str) -> dict:
    return {
        "agents": list(agent_ids),
        "fields": {
            agent_id: sorted(minimize.AGENT_FIELD_SCOPES[agent_id]) for agent_id in agent_ids
        },
    }


def _selection(agent_id: str, skill_id: str) -> Selection:
    agent = RegisteredAgent(
        id=agent_id,
        name=agent_id,
        card_url=f"http://baton.test/agents/{agent_id}/.well-known/agent-card.json",
        rpc_url=f"http://baton.test/agents/{agent_id}",
        skills=[{"id": skill_id, "name": skill_id, "description": "", "tags": []}],
        institution=None,
        registered_at=now(),
        registered_by="test",
        policy=AgentPolicy(skills={}, shares={}),
    )
    return Selection(
        agent_id=agent_id,
        skill_id=skill_id,
        reason="테스트",
        depends_on=None,
        structured_only=False,
        agent=agent,
    )


def _events(session_id: str, type: str) -> list[audit.AuditEvent]:
    return [event for event in audit.list_events(session_id=session_id) if event.type == type]


def _issue() -> mandate.Mandate:
    return mandate.issue_mandate(session_id=SESSION_ID, grants=GRANTS)


# --- 동의 게이트 (승인 ①) ----------------------------------------------------


def test_delegation_without_any_consent_is_blocked():
    with pytest.raises(ConsentError) as error:
        consent.require_consent(session_id=SESSION_ID, agent_id="bank-a")

    assert error.value.code == "no_consent"
    assert _events(SESSION_ID, audit.CONSENT_DENIED)[0].detail == {
        "code": "no_consent",
        "agent_id": "bank-a",
    }


def test_delegation_to_an_agent_outside_the_consent_scope_is_blocked():
    """동의한 것은 은행A 뿐인데 은행B 로 위임을 시도한다."""
    consent.grant_consent(session_id=SESSION_ID, scope=_consent_scope("bank-a"))

    with pytest.raises(ConsentError) as error:
        consent.require_consent(session_id=SESSION_ID, agent_id="bank-b")

    assert error.value.code == "agent_out_of_scope"
    assert _events(SESSION_ID, audit.CONSENT_DENIED)[0].detail["agent_id"] == "bank-b"


def test_delegation_after_the_consent_is_revoked_is_blocked():
    granted = consent.grant_consent(session_id=SESSION_ID, scope=_consent_scope("bank-a"))
    consent.revoke_consent(granted.id)

    with pytest.raises(ConsentError) as error:
        consent.require_consent(session_id=SESSION_ID, agent_id="bank-a")

    assert error.value.code == "revoked"


# --- 최소화 필터 (통신 계층) --------------------------------------------------


def test_injected_resident_registration_number_never_reaches_bank_a():
    """범위 밖 필드 주입 — 결과에 없고, 감사 로그에는 필드명만 남고 값은 남지 않는다."""
    payload = {**CLAIM_PAYLOAD, "resident_registration_number": INJECTED_RRN}

    result = minimize.filter_payload(
        payload,
        agent_id="bank-a",
        session_id=SESSION_ID,
        consent_scope=_consent_scope("bank-a"),
    )

    assert "resident_registration_number" not in result
    assert result == CLAIM_PAYLOAD

    blocked = _events(SESSION_ID, audit.FIELD_BLOCKED)
    assert blocked[0].detail == {
        "agent_id": "bank-a",
        "blocked_fields": ["resident_registration_number"],
    }
    # 차단한 값을 로그에 적으면 차단이 무의미해진다 — 세션의 어느 이벤트에도 값이 없어야 한다
    recorded = json.dumps(
        [event.detail for event in audit.list_events(session_id=SESSION_ID)], ensure_ascii=False
    )
    assert INJECTED_RRN not in recorded


def test_resident_registration_number_hidden_in_a_list_never_reaches_bank_a():
    """같은 주입을 허용된 잎 경로 아래 리스트에 숨긴다 — 동의·필터의 정식 경로로만 호출한다.

    범위표의 잎은 전부 스칼라다. 리스트를 통과시키면 그 안의 내용이 대조 없이 나가고 차단
    기록도 남지 않아, 감사 로그가 사실보다 적게 말하게 된다 (ADR-005).
    """
    payload = {**CLAIM_PAYLOAD, "damage_detail": [{"resident_registration_number": INJECTED_RRN}]}
    consent.grant_consent(
        session_id=SESSION_ID,
        scope=consent.build_consent_scope([_selection("bank-a", "file_relief_claim")]),
    )
    granted = consent.require_consent(session_id=SESSION_ID, agent_id="bank-a")

    result = minimize.filter_payload(
        payload, agent_id="bank-a", session_id=SESSION_ID, consent_scope=granted.scope
    )

    assert "damage_detail" not in result
    assert INJECTED_RRN not in json.dumps(result, ensure_ascii=False)
    assert _events(SESSION_ID, audit.FIELD_BLOCKED)[0].detail == {
        "agent_id": "bank-a",
        "blocked_fields": ["damage_detail"],
    }
    recorded = json.dumps(
        [event.detail for event in audit.list_events(session_id=SESSION_ID)], ensure_ascii=False
    )
    assert INJECTED_RRN not in recorded


def test_field_the_user_did_not_consent_to_is_blocked_even_though_the_agent_requires_it():
    """사용자가 성명·피해내역만 동의했다면 은행A 의 나머지 요구 항목도 나가지 않는다."""
    narrow = {"agents": ["bank-a"], "fields": {"bank-a": ["victim_name", "damage_detail"]}}

    result = minimize.filter_payload(
        CLAIM_PAYLOAD, agent_id="bank-a", session_id=SESSION_ID, consent_scope=narrow
    )

    assert set(result) == {"victim_name", "damage_detail"}
    assert _events(SESSION_ID, audit.FIELD_BLOCKED)[0].detail["blocked_fields"] == [
        "claim_reason",
        "victim_address",
        "victim_birth_date",
        "victim_contact",
    ]


def test_unknown_agent_receives_nothing():
    """레지스트리에 없는 이름으로 필터를 통과시키려는 시도 — 범위가 없으면 전부 차단이다."""
    result = minimize.filter_payload(
        CLAIM_PAYLOAD,
        agent_id="evil",
        session_id=SESSION_ID,
        consent_scope={"agents": ["evil"], "fields": {"evil": sorted(CLAIM_PAYLOAD)}},
    )

    assert result == {}
    assert _events(SESSION_ID, audit.FIELD_BLOCKED)[0].detail["blocked_fields"] == sorted(
        CLAIM_PAYLOAD
    )


# --- 위임장 (승인 ②) ---------------------------------------------------------


def test_execution_without_a_mandate_is_blocked():
    with pytest.raises(MandateError) as error:
        mandate.verify_mandate(
            "m-없는-위임장",
            session_id=SESSION_ID,
            agent_id="bank-a",
            action="file_relief_claim",
        )

    assert error.value.code == "not_found"
    assert _events(SESSION_ID, audit.MANDATE_REJECTED)[0].detail["code"] == "not_found"


def test_expired_mandate_is_blocked():
    issued = mandate.issue_mandate(session_id=SESSION_ID, grants=GRANTS, ttl_minutes=-1)

    with pytest.raises(MandateError) as error:
        mandate.verify_mandate(
            issued.id, session_id=SESSION_ID, agent_id="bank-a", action="file_relief_claim"
        )

    assert error.value.code == "expired"
    assert _events(SESSION_ID, audit.MANDATE_REJECTED)[0].detail["code"] == "expired"


def test_mandate_scope_tampered_in_the_database_fails_the_signature():
    """DB 를 직접 열어 범위에 은행B 를 끼워 넣는다 — 서명이 범위를 덮고 있어야 막힌다."""
    issued = _issue()
    with connect() as conn:
        conn.execute(
            "UPDATE mandates SET scope = ? WHERE id = ?",
            (
                json.dumps(
                    {"grants": {**GRANTS, "bank-b": ["file_relief_claim"]}}, ensure_ascii=False
                ),
                issued.id,
            ),
        )

    with pytest.raises(MandateError) as error:
        mandate.verify_mandate(
            issued.id, session_id=SESSION_ID, agent_id="bank-b", action="file_relief_claim"
        )

    assert error.value.code == "bad_signature"
    assert _events(SESSION_ID, audit.MANDATE_REJECTED)[0].detail["code"] == "bad_signature"


def test_revoked_mandate_is_blocked():
    issued = _issue()
    mandate.revoke_mandate(issued.id)

    with pytest.raises(MandateError) as error:
        mandate.verify_mandate(
            issued.id, session_id=SESSION_ID, agent_id="bank-a", action="file_relief_claim"
        )

    assert error.value.code == "revoked"


def test_agent_outside_the_mandate_scope_is_blocked():
    issued = _issue()

    with pytest.raises(MandateError) as error:
        mandate.verify_mandate(
            issued.id, session_id=SESSION_ID, agent_id="credit-guard", action="file_relief_claim"
        )

    assert error.value.code == "agent_out_of_scope"


def test_action_outside_the_mandate_scope_is_blocked():
    """위임한 행위는 신청서 제출까지다 — 범위에 없는 스킬은 실행되지 않는다."""
    issued = _issue()

    with pytest.raises(MandateError) as error:
        mandate.verify_mandate(
            issued.id, session_id=SESSION_ID, agent_id="bank-a", action="transfer_money"
        )

    assert error.value.code == "action_out_of_scope"


def test_a_mandate_from_another_session_does_not_authorize_this_one():
    """세션 A 로 발급한 위임장 id 를 주워다 세션 B 의 실행을 승인시키려 한다.

    서명이 세션을 덮고 있어도 검증이 대조하지 않으면 위임장은 세션에 묶이지 않는다 — id 하나가
    아무 세션에서나 통하는 열쇠가 된다.
    """
    issued = _issue()

    with pytest.raises(MandateError) as error:
        mandate.verify_mandate(
            issued.id,
            session_id=OTHER_SESSION_ID,
            agent_id="bank-a",
            action="file_relief_claim",
        )

    assert error.value.code == "session_mismatch"


def test_the_cross_session_rejection_stays_out_of_the_issuing_sessions_stream():
    """거부 이벤트는 호출자의 세션에 남는다 — 남의 이벤트가 내 SSE 스트림에 섞이면 안 된다 (ADR-005)."""
    issued = _issue()

    with pytest.raises(MandateError):
        mandate.verify_mandate(
            issued.id,
            session_id=OTHER_SESSION_ID,
            agent_id="bank-a",
            action="file_relief_claim",
        )

    assert [
        event.detail["code"] for event in _events(OTHER_SESSION_ID, audit.MANDATE_REJECTED)
    ] == ["session_mismatch"]
    assert _events(SESSION_ID, audit.MANDATE_REJECTED) == []


def test_a_pair_that_was_never_granted_is_blocked_even_though_both_values_are_in_scope():
    """금감원에게 피해구제 신청 접수를 시킨다 — 두 값 모두 위임장 안에 있으나 짝이 아니다.

    피해구제 신청을 접수하는 주체는 금융회사이고 금감원이 아니다 (PROCESS.md 「PRD와의 차이」 #3).
    에이전트와 행위를 따로 검사하면 발급한 적 없는 이 조합이 통과한다.
    """
    issued = _issue()

    with pytest.raises(MandateError) as error:
        mandate.verify_mandate(
            issued.id,
            session_id=SESSION_ID,
            agent_id="fss-relief",
            action="file_relief_claim",
        )

    assert error.value.code == "action_out_of_scope"
