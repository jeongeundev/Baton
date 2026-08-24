"""모의 마이데이터 서버(server/mydata/server.py) 검증.

증명 대상은 셋이다. (1) 응답이 마이데이터 표준 API 규격의 형식을 따른다 (ADR-010).
(2) 접근토큰 없이는 계좌·거래내역이 나가지 않는다 — 모의 인증이라도 게이트는 실물이다.
(3) 거래 일시는 절대 날짜가 아니라 조회 시점 기준으로 조립되며, 기준 시각을 주입하면 결정론적이다.
규격 출처와 미확인 항목은 server/mydata/README.md 를 따른다.
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from server.mydata import create_mydata_app
from server.mydata import server as mydata

KST = timezone(timedelta(hours=9))
FIXED_NOW = datetime(2026, 8, 21, 16, 30, tzinfo=KST)

TRAN_ID = "BATONDEMO20260821000001"

# 은행-004 응답의 거래 1건이 가질 수 있는 필드 (규격 표 그대로 — 선택 필드는 미회신 가능)
TRANSACTION_FIELDS = {
    "trans_dtime",
    "trans_no",
    "trans_type",
    "trans_class",
    "currency_code",
    "trans_amt",
    "balance_amt",
    "paid_in_cnt",
    "trans_memo",
}
REQUIRED_TRANSACTION_FIELDS = {
    "trans_dtime",
    "trans_type",
    "trans_class",
    "trans_amt",
    "balance_amt",
}


@pytest.fixture
def app(monkeypatch):
    """조회 시점을 고정한 앱 — 시각이 고정되면 응답 전체가 결정론적이다."""
    monkeypatch.setattr(mydata, "_now", lambda: FIXED_NOW)
    return create_mydata_app()


@pytest.fixture
async def client(app):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://mydata.test", timeout=5
    ) as http_client:
        yield http_client


def _token_form() -> dict:
    return {
        "org_code": mydata.ORG_CODE,
        "grant_type": "authorization_code",
        "code": mydata.DEMO_AUTHORIZATION_CODE,
        "client_id": mydata.DEMO_CLIENT_ID,
        "client_secret": mydata.DEMO_CLIENT_SECRET,
        "redirect_uri": mydata.DEMO_REDIRECT_URI,
    }


async def _issue_token(client: httpx.AsyncClient) -> str:
    response = await client.post(
        mydata.TOKEN_PATH, data=_token_form(), headers={"x-api-tran-id": TRAN_ID}
    )
    assert response.status_code == 200
    return response.json()["access_token"]


async def _get_transactions(client: httpx.AsyncClient, **overrides) -> dict:
    token = await _issue_token(client)
    body = {
        "org_code": mydata.ORG_CODE,
        "account_num": mydata.PRIMARY_ACCOUNT_NUM,
        "seqno": "001",
        "from_date": "20260101",
        "to_date": "20261231",
        "limit": 500,
    }
    body.update(overrides)
    response = await client.post(
        mydata.TRANSACTIONS_PATH,
        json=body,
        headers={"Authorization": f"Bearer {token}", "x-api-tran-id": TRAN_ID},
    )
    assert response.status_code == 200
    return response.json()


# --- 규격 형식 ---------------------------------------------------------------


async def test_token_issue_returns_the_spec_fields(client):
    response = await client.post(
        mydata.TOKEN_PATH, data=_token_form(), headers={"x-api-tran-id": TRAN_ID}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "Bearer"  # 규격 고정값
    assert set(body) == {
        "token_type",
        "access_token",
        "expires_in",
        "refresh_token",
        "refresh_token_expires_in",
        "scope",
    }
    # 거래고유번호는 응답 헤더로 되돌려준다
    assert response.headers["x-api-tran-id"] == TRAN_ID


async def test_token_issue_refuses_a_wrong_authorization_code(client):
    form = _token_form() | {"code": "not-the-consented-code"}

    response = await client.post(mydata.TOKEN_PATH, data=form)

    # OAuth 2.0 API 는 rsp_code 를 쓰지 않는다 (기본 규격) — 표준 OAuth 오류 형식이어야 한다
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_grant"


async def test_account_list_follows_the_spec_envelope(client):
    token = await _issue_token(client)

    response = await client.get(
        mydata.ACCOUNTS_PATH,
        params={"org_code": mydata.ORG_CODE, "limit": 500},
        headers={"Authorization": f"Bearer {token}", "x-api-tran-id": TRAN_ID},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["rsp_code"] == mydata.RSP_CODE_OK
    assert isinstance(body["rsp_msg"], str)
    assert body["search_timestamp"] == FIXED_NOW.strftime("%Y%m%d%H%M%S")
    assert body["account_cnt"] == len(body["account_list"])
    assert "next_page" not in body  # 마지막 페이지면 미회신
    assert set(body["account_list"][0]) == {
        "account_num",
        "is_consent",
        "seqno",
        "is_foreign_deposit",
        "prod_name",
        "is_minus",
        "account_type",
        "account_status",
    }


async def test_transaction_list_follows_the_spec_fields(client):
    body = await _get_transactions(client)

    assert body["rsp_code"] == mydata.RSP_CODE_OK
    assert body["trans_cnt"] == len(body["trans_list"])
    for transaction in body["trans_list"]:
        assert set(transaction) <= TRANSACTION_FIELDS
        assert REQUIRED_TRANSACTION_FIELDS <= set(transaction)
        assert len(transaction["trans_dtime"]) == 14  # YYYYMMDDhhmmss
        assert transaction["trans_type"] in mydata.TRANS_TYPE_CODES
        assert transaction["currency_code"] == "KRW"


async def test_account_holder_without_a_token_is_refused(client):
    response = await client.post(
        mydata.ACCOUNT_HOLDER_PATH,
        json={"org_code": mydata.ORG_CODE, "account_num": mydata.PRIMARY_ACCOUNT_NUM},
    )

    assert response.status_code == 401
    assert response.json()["rsp_code"] == mydata.RSP_CODE_UNAUTHORIZED
    assert "holder" not in response.json()


async def test_account_holder_returns_the_demo_source_with_the_spec_envelope(client):
    token = await _issue_token(client)

    response = await client.post(
        mydata.ACCOUNT_HOLDER_PATH,
        json={"org_code": mydata.ORG_CODE, "account_num": mydata.PRIMARY_ACCOUNT_NUM},
        headers={"Authorization": f"Bearer {token}", "x-api-tran-id": TRAN_ID},
    )

    source = json.loads(
        (Path(mydata.__file__).parent / "data" / "account_holder.json").read_text(
            encoding="utf-8"
        )
    )
    assert response.status_code == 200
    assert response.headers["x-api-tran-id"] == TRAN_ID
    assert response.json() == {
        "rsp_code": mydata.RSP_CODE_OK,
        "rsp_msg": "정상 처리되었습니다",
        "holder": source["holder"],
    }


# --- 동의(접근토큰) 게이트 ---------------------------------------------------


async def test_account_list_without_a_token_is_refused(client):
    response = await client.get(
        mydata.ACCOUNTS_PATH, params={"org_code": mydata.ORG_CODE, "limit": 500}
    )

    assert response.status_code == 401
    body = response.json()
    assert body["rsp_code"] == mydata.RSP_CODE_UNAUTHORIZED
    assert "account_list" not in body


async def test_transactions_without_a_token_are_refused(client):
    response = await client.post(
        mydata.TRANSACTIONS_PATH,
        json={
            "org_code": mydata.ORG_CODE,
            "account_num": mydata.PRIMARY_ACCOUNT_NUM,
            "from_date": "20260101",
            "to_date": "20261231",
            "limit": 500,
        },
    )

    assert response.status_code == 401
    assert response.json()["rsp_code"] == mydata.RSP_CODE_UNAUTHORIZED
    assert "trans_list" not in response.json()


async def test_an_unissued_token_is_refused(client):
    response = await client.get(
        mydata.ACCOUNTS_PATH,
        params={"org_code": mydata.ORG_CODE, "limit": 500},
        headers={"Authorization": "Bearer forged-token"},
    )

    assert response.status_code == 401


# --- 합성 거래내역: 진단이 성립하는가 ----------------------------------------


async def test_the_anomaly_matches_the_prd_scenario(client):
    body = await _get_transactions(client)

    anomalies = [
        transaction
        for transaction in body["trans_list"]
        if transaction["trans_amt"] == 4980000
    ]
    assert len(anomalies) == 1
    # PRD 시나리오: 오늘 14:02 · 4,980,000원 이체(출금)
    assert anomalies[0]["trans_dtime"] == FIXED_NOW.strftime("%Y%m%d") + "140200"
    assert anomalies[0]["trans_type"] == "02"


async def test_the_baseline_pattern_makes_the_anomaly_stand_out(client):
    body = await _get_transactions(client)

    withdrawals = [
        transaction["trans_amt"]
        for transaction in body["trans_list"]
        if transaction["trans_type"] == "02"
    ]
    baseline = sorted(withdrawals)[:-1]

    assert len(baseline) >= 20  # 평소 패턴이 충분히 많다
    assert max(baseline) * 2 < 4980000  # 이상거래는 평소 최대 출금의 두 배를 넘는다


async def test_transaction_times_are_built_from_the_given_now(client):
    """절대 날짜가 아니라 기준 시각 기준으로 조립된다 — 기준 시각이 바뀌면 날짜도 따라 움직인다."""
    today = mydata.build_transaction_list(now=FIXED_NOW)
    a_week_later = mydata.build_transaction_list(now=FIXED_NOW + timedelta(days=7))

    assert today[-1]["trans_dtime"][:8] == FIXED_NOW.strftime("%Y%m%d")
    assert a_week_later[-1]["trans_dtime"][:8] == (FIXED_NOW + timedelta(days=7)).strftime(
        "%Y%m%d"
    )


async def test_the_same_now_reproduces_the_same_transactions(client):
    first = await _get_transactions(client)
    second = await _get_transactions(client)

    assert first == second
    assert first["trans_list"] == mydata.build_transaction_list(now=FIXED_NOW)


async def test_transactions_are_filtered_by_the_requested_date_range(client):
    since = (FIXED_NOW - timedelta(days=6)).strftime("%Y%m%d")

    body = await _get_transactions(
        client, from_date=since, to_date=FIXED_NOW.strftime("%Y%m%d")
    )

    assert body["trans_cnt"] == 3  # 급여(5일 전) · 생활비 이체(3일 전) · 이상거래(당일)
    assert all(transaction["trans_dtime"][:8] >= since for transaction in body["trans_list"])


async def test_a_long_list_is_paged_with_a_cursor(client):
    first = await _get_transactions(client, limit=10)

    assert first["trans_cnt"] == 10
    assert first["next_page"]

    second = await _get_transactions(client, limit=10, next_page=first["next_page"])

    assert second["trans_list"][0] not in first["trans_list"]


async def test_an_unknown_account_is_refused_with_a_response_code(client):
    token = await _issue_token(client)

    response = await client.post(
        mydata.TRANSACTIONS_PATH,
        json={
            "org_code": mydata.ORG_CODE,
            "account_num": "9999999999999",
            "from_date": "20260101",
            "to_date": "20261231",
            "limit": 500,
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 404
    assert response.json()["rsp_code"] == mydata.RSP_CODE_ACCOUNT_NOT_FOUND
    assert "trans_list" not in response.json()
