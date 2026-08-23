"""마이데이터 수신·암호화 보관(server/orchestrator/profile.py) 검증.

증명 대상은 넷이다.
(1) 허브는 마이데이터 서버와 HTTP 로만 대화한다 — 실제 앱에 붙여 4콜(토큰·계좌·신원·거래내역)을
    왕복시킨다. 데이터 파일을 읽지 않는다는 것이 ADR-004 의 경계다.
(2) 보관은 암호문이다 — 저장된 바이트 안에 계좌번호가 없다 (ADR-010).
(3) 화면에 나가는 형태(masked_profile)에는 원문 계좌번호도 거래 상세도 없다.
(4) 감사 로그에는 값이 아니라 사실만 남는다 — 감사 로그는 사용자 화면에 그대로 나간다.
"""

import base64
import json
import logging
from datetime import date, timedelta

import httpx
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from server.orchestrator import audit, profile
from server.orchestrator.db import connect
from server.run import create_root_app

BASE_URL = "http://baton.test"

# 동의 화면이 넘겨주는 인가코드 (모의 발급 — server/mydata/README.md)
DEMO_AUTHORIZATION_CODE = "baton-demo-consent-code"

ACCOUNT_NUM = "1102345678901"
SAVINGS_ACCOUNT_NUM = "1102345612345"
ANOMALY_AMOUNT = 4980000
RESIDENT_REGISTRATION_NUMBER = "910417-1234567"

SESSION_ID = "s-1"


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


def _sample_profile() -> dict:
    """fetch_profile 이 만드는 것과 같은 모양의 요약 프로필 (보관·마스킹 테스트의 입력)."""
    return {
        "org_code": "B010000001",
        "institution_name": "은행A",
        "holder": {
            "name": "김도현",
            "birth_date": "1991-04-17",
            "address": "서울특별시 강남구 테헤란로 1",
            "phone": "02-3456-7890",
            "mobile": "010-2345-6789",
            "email": "dohyun@example.test",
            "resident_registration_number": RESIDENT_REGISTRATION_NUMBER,
        },
        "accounts": [
            {
                "account_num": ACCOUNT_NUM,
                "prod_name": "생활비 입출금통장",
                "account_type": "1000",
                "account_status": "01",
                "seqno": "001",
            },
            {
                "account_num": SAVINGS_ACCOUNT_NUM,
                "prod_name": "12개월 정기적금",
                "account_type": "1100",
                "account_status": "01",
                "seqno": "002",
            },
        ],
        "primary_account_num": ACCOUNT_NUM,
        "transactions": [
            {
                "trans_dtime": "20260821140200",
                "trans_no": "20260821001",
                "trans_type": "02",
                "trans_class": "즉시이체",
                "currency_code": "KRW",
                "trans_amt": ANOMALY_AMOUNT,
                "balance_amt": 120000,
                "trans_memo": "즉시이체",
            }
        ],
        "period": {"from_date": "20260523", "to_date": "20260821"},
        "fetched_at": "2026-08-21T16:30:00+09:00",
    }


def _stored_row(session_id: str = SESSION_ID):
    with connect() as conn:
        return conn.execute(
            "SELECT nonce, ciphertext FROM profiles WHERE session_id = ?", (session_id,)
        ).fetchone()


# --- 수신: HTTP 로만 대화한다 -------------------------------------------------


async def test_fetch_profile_receives_the_accounts_and_the_transactions(received):
    assert received["org_code"] == profile.ORG_CODE
    assert received["institution_name"] == "은행A"
    assert [account["account_num"] for account in received["accounts"]] == [
        ACCOUNT_NUM,
        SAVINGS_ACCOUNT_NUM,
    ]
    # 거래내역이 조회된 계좌는 수시입출금 계좌다
    assert received["primary_account_num"] == ACCOUNT_NUM
    assert received["holder"] == _sample_profile()["holder"]

    anomalies = [
        transaction
        for transaction in received["transactions"]
        if transaction["trans_amt"] == ANOMALY_AMOUNT
    ]
    assert len(anomalies) == 1
    # PRD 시나리오: 오늘 14:02 · 4,980,000원 이체(출금)
    assert anomalies[0]["trans_dtime"] == date.today().strftime("%Y%m%d") + "140200"
    assert anomalies[0]["trans_type"] == "02"


async def test_fetch_profile_records_the_lookup_period(client):
    received = await profile.fetch_profile(
        base_url=BASE_URL,
        authorization_code=DEMO_AUTHORIZATION_CODE,
        http_client=client,
        lookback_days=30,
    )

    today = date.today()
    assert received["period"] == {
        "from_date": (today - timedelta(days=30)).strftime("%Y%m%d"),
        "to_date": today.strftime("%Y%m%d"),
    }
    assert all(
        received["period"]["from_date"] <= transaction["trans_dtime"][:8]
        for transaction in received["transactions"]
    )
    assert received["fetched_at"]


async def test_a_wrong_authorization_code_raises_instead_of_an_empty_profile(client):
    """동의 없이 받은 것처럼 빈 프로필을 돌려주면 진단이 조용히 틀어진다."""
    with pytest.raises(profile.MydataError):
        await profile.fetch_profile(
            base_url=BASE_URL,
            authorization_code="not-the-consented-code",
            http_client=client,
        )


async def test_every_page_of_transactions_is_collected(client, monkeypatch, received):
    """규격은 커서 페이징이다 — 한 페이지만 받으면 진단이 일부 거래를 못 본다."""
    monkeypatch.setattr(profile, "PAGE_LIMIT", 10)

    paged = await profile.fetch_profile(
        base_url=BASE_URL, authorization_code=DEMO_AUTHORIZATION_CODE, http_client=client
    )

    assert len(paged["transactions"]) > 10  # 한 페이지로는 끝나지 않는 양이다
    assert [transaction["trans_no"] for transaction in paged["transactions"]] == [
        transaction["trans_no"] for transaction in received["transactions"]
    ]


async def test_an_account_holder_lookup_failure_raises_instead_of_using_empty_identity(
    client, monkeypatch
):
    monkeypatch.setattr(profile, "ACCOUNT_HOLDER_PATH", "/demo/missing-account-holder")

    with pytest.raises(profile.MydataError, match="신원 조회 실패"):
        await profile.fetch_profile(
            base_url=BASE_URL,
            authorization_code=DEMO_AUTHORIZATION_CODE,
            http_client=client,
        )


# --- 보관: 평문으로 남기지 않는다 ---------------------------------------------


def test_the_stored_bytes_do_not_contain_the_account_number():
    profile.save_profile(SESSION_ID, _sample_profile())

    row = _stored_row()

    assert len(row["nonce"]) == profile.NONCE_BYTES
    assert ACCOUNT_NUM.encode() not in row["ciphertext"]
    assert "생활비 입출금통장".encode() not in row["ciphertext"]


def test_save_and_load_round_trips_the_profile():
    original = _sample_profile()

    profile.save_profile(SESSION_ID, original)

    assert profile.load_profile(SESSION_ID) == original  # 한글 포함 원본 그대로


def test_the_configured_key_and_the_session_decrypt_the_record(monkeypatch):
    """환경변수의 키로 복호화되고, 암호문은 세션에 묶여 있다 (AAD)."""
    key = AESGCM.generate_key(bit_length=256)
    monkeypatch.setenv(profile.ENCRYPTION_KEY_ENV, base64.b64encode(key).decode())

    profile.save_profile(SESSION_ID, _sample_profile())

    row = _stored_row()
    plaintext = AESGCM(key).decrypt(row["nonce"], row["ciphertext"], SESSION_ID.encode())
    assert json.loads(plaintext) == _sample_profile()


def test_saving_again_overwrites_the_session_profile():
    profile.save_profile(SESSION_ID, _sample_profile())
    updated = _sample_profile() | {"primary_account_num": SAVINGS_ACCOUNT_NUM}

    profile.save_profile(SESSION_ID, updated)

    assert profile.load_profile(SESSION_ID) == updated
    with connect() as conn:
        assert conn.execute("SELECT COUNT(*) AS count FROM profiles").fetchone()["count"] == 1


def test_saving_works_without_the_encryption_key_env(monkeypatch, caplog):
    """키가 없어도 기동·저장은 계속된다 — 데모 세션 데이터라 재생성이 가능하다. 다만 경고를 남긴다."""
    monkeypatch.delenv(profile.ENCRYPTION_KEY_ENV, raising=False)
    monkeypatch.setattr(profile, "_fallback_key", None)  # 경고는 키를 만들 때 한 번 남는다

    with caplog.at_level(logging.WARNING):
        profile.save_profile(SESSION_ID, _sample_profile())

    assert profile.load_profile(SESSION_ID) == _sample_profile()
    assert any("재기동" in record.getMessage() for record in caplog.records)


def test_an_unknown_session_has_no_profile():
    assert profile.load_profile("s-unknown") is None
    assert profile.masked_profile("s-unknown") is None


# --- 화면에 나가는 형태 -------------------------------------------------------


def test_masked_profile_hides_the_account_number_and_the_transaction_detail():
    profile.save_profile(SESSION_ID, _sample_profile())

    masked = profile.masked_profile(SESSION_ID)

    assert masked["accounts"][0]["account_num"] == "110******8901"  # 앞 3 + 뒤 4
    assert masked["accounts"][0]["prod_name"] == "생활비 입출금통장"
    assert masked["institution_name"] == "은행A"
    assert masked["holder"] == {
        "name": "김*현",
        "birth_date": "1991",
        "address": "서울특별시 강남구",
        "phone": "02-3456-****",
        "mobile": "010-2345-****",
        "email": "d*****@example.test",
    }
    assert masked["transaction_count"] == 1  # 건수와 기간만 나간다
    assert masked["period"] == _sample_profile()["period"]
    assert masked["fetched_at"] == _sample_profile()["fetched_at"]

    rendered = json.dumps(masked, ensure_ascii=False)
    assert ACCOUNT_NUM not in rendered
    assert SAVINGS_ACCOUNT_NUM not in rendered
    assert "transactions" not in masked
    assert str(ANOMALY_AMOUNT) not in rendered  # 거래 상세(금액·적요)는 나가지 않는다
    assert "즉시이체" not in rendered
    assert RESIDENT_REGISTRATION_NUMBER not in rendered
    assert "resident_registration_number" not in rendered


# --- 감사 로그: 값이 아니라 사실만 --------------------------------------------


def test_audit_records_facts_not_values():
    profile.save_profile(SESSION_ID, _sample_profile())

    events = [
        event
        for event in audit.list_events(session_id=SESSION_ID)
        if event.type == audit.MYDATA_RECEIVED
    ]

    assert len(events) == 1
    detail = events[0].detail
    assert events[0].actor == "hub"
    assert detail["institution_name"] == "은행A"
    assert detail["account_count"] == 2
    assert detail["transaction_count"] == 1
    assert detail["period"] == _sample_profile()["period"]
    # 받은 필드명 목록 — "무엇을 받았는지"는 값 없이도 드러난다
    assert "account_num" in detail["received_fields"]["accounts"]
    assert "trans_amt" in detail["received_fields"]["transactions"]
    assert detail["received_fields"]["holder"] == sorted(_sample_profile()["holder"])

    rendered = json.dumps(detail, ensure_ascii=False)
    assert ACCOUNT_NUM not in rendered
    assert SAVINGS_ACCOUNT_NUM not in rendered
    assert str(ANOMALY_AMOUNT) not in rendered
    assert "즉시이체" not in rendered
    assert RESIDENT_REGISTRATION_NUMBER not in rendered
