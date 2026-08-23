"""모의 마이데이터 서버 — 마이데이터 표준 API 규격 호환 라우트 (ADR-010).

라우트 경로·요청/응답 필드명·페이징·코드값은 금융분야 마이데이터 테스트베드가 게시한 규격을 따른다.
규격 출처와 버전, 그리고 확인하지 못해 데모 임의값으로 둔 항목은 server/mydata/README.md 에 적었다.

합성 데이터는 이 디렉토리 밖으로 나가지 않는다 — orchestrator·web 은 data/*.json 을 읽지 않고
아래 라우트로만 접근한다 (ADR-004).
"""

import json
import secrets
from datetime import datetime, time, timedelta
from pathlib import Path
from urllib.parse import parse_qsl

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

# 규격 경로 — <base path>/<version>/<industry>/<resource>
TOKEN_PATH = "/v2/oauth/2.0/token"  # 개별인증-002 접근토큰 발급
ACCOUNTS_PATH = "/v2/bank/accounts"  # 은행-001 계좌 목록 조회
TRANSACTIONS_PATH = "/v2/bank/accounts/deposit/transactions"  # 은행-004 수신계좌 거래내역 조회
ACCOUNT_HOLDER_PATH = "/demo/account-holder"  # 표준에 없는 데모 회원정보 조회 (README 참조)

# 세부 응답코드 — 형식(aN 5)만 규격이고 값은 데모 임의값이다 (별첨1 미공개, README 참조)
RSP_CODE_OK = "00000"
RSP_CODE_UNAUTHORIZED = "40101"
RSP_CODE_ACCOUNT_NOT_FOUND = "40402"

# 은행-004 거래유형 코드 (규격 표 그대로)
TRANS_TYPE_CODES = {
    "01": "신규",
    "02": "출금",
    "03": "입금",
    "04": "정정(입금)",
    "05": "정정(출금)",
    "06": "출금취소(입금)",
    "07": "입금취소(출금)",
    "98": "기타(입금)",
    "99": "기타(출금)",
}

# 모의 인증 — 실제 인가코드 발급·mTLS 는 범위 밖이다 (ADR-010). 동의 화면이 넘겨줄 고정값.
DEMO_AUTHORIZATION_CODE = "baton-demo-consent-code"
DEMO_CLIENT_ID = "batondemoclientid"
DEMO_CLIENT_SECRET = "batondemoclientsecret"
DEMO_REDIRECT_URI = "http://localhost:3000/mydata/callback"
TOKEN_REQUEST_FIELDS = (
    "org_code",
    "grant_type",
    "code",
    "client_id",
    "client_secret",
    "redirect_uri",
)
TOKEN_EXPIRES_IN = 86400
REFRESH_TOKEN_EXPIRES_IN = 7776000
SCOPE = "bank"

_DATA_DIR = Path(__file__).parent / "data"
_ACCOUNTS = json.loads((_DATA_DIR / "bank_accounts.json").read_text(encoding="utf-8"))
_TRANSACTIONS = json.loads((_DATA_DIR / "bank_transactions.json").read_text(encoding="utf-8"))
_ACCOUNT_HOLDER = json.loads((_DATA_DIR / "account_holder.json").read_text(encoding="utf-8"))

ORG_CODE = _ACCOUNTS["org_code"]
PRIMARY_ACCOUNT_NUM = _TRANSACTIONS["account_num"]
ACCOUNT_NUMS = frozenset(account["account_num"] for account in _ACCOUNTS["account_list"])


class TransactionsRequest(BaseModel):
    """은행-004 요청 body — 필드명·필수 여부는 규격 그대로다."""

    org_code: str
    account_num: str
    seqno: str | None = None
    from_date: str
    to_date: str
    next_page: str | None = None
    limit: int = Field(ge=1, le=500)  # 규격 최대 500


class AccountHolderRequest(BaseModel):
    """비표준 데모 라우트 요청 — 전송요구된 계좌의 회원정보만 돌려준다."""

    org_code: str
    account_num: str


def _now() -> datetime:
    """조회 시점. 테스트는 이 함수를 고정해 결정론적으로 검증한다."""
    return datetime.now().astimezone()


def _at(now: datetime, days_ago: int, hhmm: str) -> datetime:
    hour, minute = (int(part) for part in hhmm.split(":"))
    day = (now - timedelta(days=days_ago)).date()
    return datetime.combine(day, time(hour, minute), tzinfo=now.tzinfo)


def build_transaction_list(*, now: datetime) -> list[dict]:
    """거래내역을 조회 시점 기준으로 조립한다.

    data/*.json 에는 절대 시각이 없다 — 상대 오프셋(days_ago)과 시각만 있다. 심사 기간 중
    어느 날 접속해도 이상거래가 "오늘 오후"여야 하기 때문이다.
    정렬은 과거→현재 오름차순(규격에 정렬 규정 없음). 잔액은 개시 잔액부터 누적해 계산한다.
    """
    anomaly = _TRANSACTIONS["anomaly"]
    moments = [
        (_at(now, days_ago, template["time"]), template)
        for template in _TRANSACTIONS["recurring"]
        for days_ago in template["days_ago"]
    ]
    moments.append((_at(now, anomaly["days_ago"], anomaly["time"]), anomaly))
    moments.sort(key=lambda moment: moment[0])

    balance = _TRANSACTIONS["opening_balance_krw"]
    seq_by_day: dict[str, int] = {}
    transactions = []
    for occurred_at, template in moments:
        amount = template["amount_krw"]
        balance += amount if template["trans_type"] == "03" else -amount
        day = occurred_at.strftime("%Y%m%d")
        seq_by_day[day] = seq_by_day.get(day, 0) + 1
        transactions.append(
            {
                "trans_dtime": occurred_at.strftime("%Y%m%d%H%M%S"),
                "trans_no": f"{day}{seq_by_day[day]:03d}",
                "trans_type": template["trans_type"],
                "trans_class": template["trans_class"],
                "currency_code": _TRANSACTIONS["currency_code"],
                "trans_amt": amount,
                "balance_amt": balance,
                # paid_in_cnt 는 해당 없으므로 미회신 (규격: 선택)
                "trans_memo": template["trans_memo"],
            }
        )
    return transactions


def _page(items: list, limit: int, next_page: str | None) -> tuple[list, str | None]:
    """커서 기반 페이징. 커서는 목록 인덱스 문자열이다 (규격은 형식을 정하지 않는다)."""
    start = int(next_page) if next_page and next_page.isdigit() else 0
    window = items[start : start + limit]
    following = start + len(window)
    return window, (str(following) if following < len(items) else None)


def _error(status: int, rsp_code: str, rsp_msg: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"rsp_code": rsp_code, "rsp_msg": rsp_msg})


def _oauth_error(error: str, description: str) -> JSONResponse:
    """OAuth 2.0 API 는 rsp_code 를 쓰지 않는다 (기본 규격) — 표준 OAuth 오류 형식으로 답한다."""
    return JSONResponse(status_code=400, content={"error": error, "error_description": description})


def create_mydata_app() -> FastAPI:
    """모의 마이데이터 서버 앱. 발급한 토큰은 앱 인스턴스 안에만 산다 (데모 세션 범위)."""
    app = FastAPI(title="모의 마이데이터 서버")
    issued_tokens: set[str] = set()

    @app.middleware("http")
    async def echo_tran_id(request: Request, call_next):
        """거래고유번호는 응답에도 실린다. 요청에 없으면 서버가 채번한다 (모의 처리)."""
        response = await call_next(request)
        response.headers["x-api-tran-id"] = request.headers.get(
            "x-api-tran-id"
        ) or f"BATON{secrets.token_hex(10).upper()}"
        return response

    def is_authorized(authorization: str | None) -> bool:
        """모의 인증이라도 이 게이트는 실물이다 — 동의 없이 데이터가 나가지 않는다."""
        if not authorization or not authorization.startswith("Bearer "):
            return False
        return authorization.removeprefix("Bearer ") in issued_tokens

    @app.post(TOKEN_PATH)
    async def issue_token(request: Request) -> JSONResponse:
        # application/x-www-form-urlencoded — 규격이 정한 요청 형식.
        # starlette 의 form 파서는 python-multipart 를 요구하므로 표준 라이브러리로 읽는다.
        form = dict(parse_qsl((await request.body()).decode()))
        missing = [field for field in TOKEN_REQUEST_FIELDS if not form.get(field)]
        if missing:
            return _oauth_error("invalid_request", f"필수 파라미터가 빠졌다: {', '.join(missing)}")
        if form["grant_type"] != "authorization_code":
            return _oauth_error("unsupported_grant_type", "authorization_code 만 지원한다")
        if form["code"] != DEMO_AUTHORIZATION_CODE:
            return _oauth_error("invalid_grant", "동의 화면에서 발급된 인가코드가 아니다")

        token = secrets.token_urlsafe(32)
        issued_tokens.add(token)
        return JSONResponse(
            {
                "token_type": "Bearer",
                "access_token": token,
                "expires_in": TOKEN_EXPIRES_IN,
                "refresh_token": secrets.token_urlsafe(32),
                "refresh_token_expires_in": REFRESH_TOKEN_EXPIRES_IN,
                "scope": SCOPE,
            }
        )

    @app.get(ACCOUNTS_PATH)
    async def list_accounts(
        org_code: str = Query(...),
        limit: int = Query(..., ge=1, le=500),
        search_timestamp: str | None = Query(None),
        next_page: str | None = Query(None),
        authorization: str | None = Header(None),
    ):
        if not is_authorized(authorization):
            return _error(401, RSP_CODE_UNAUTHORIZED, "유효한 접근토큰이 없다")

        page, following = _page(_ACCOUNTS["account_list"], limit, next_page)
        return {
            "rsp_code": RSP_CODE_OK,
            "rsp_msg": "정상 처리되었습니다",
            "search_timestamp": _now().strftime("%Y%m%d%H%M%S"),
            **({"next_page": following} if following else {}),
            "account_cnt": len(page),
            "account_list": page,
        }

    @app.post(TRANSACTIONS_PATH)
    async def list_transactions(
        query: TransactionsRequest,
        authorization: str | None = Header(None),
    ):
        if not is_authorized(authorization):
            return _error(401, RSP_CODE_UNAUTHORIZED, "유효한 접근토큰이 없다")
        if query.account_num not in ACCOUNT_NUMS:
            return _error(404, RSP_CODE_ACCOUNT_NOT_FOUND, "전송요구된 계좌가 아니다")

        # 거래내역을 가진 계좌는 입출금 계좌 하나다 (적금 계좌는 빈 목록)
        source = (
            build_transaction_list(now=_now())
            if query.account_num == PRIMARY_ACCOUNT_NUM
            else []
        )
        in_range = [
            transaction
            for transaction in source
            if query.from_date <= transaction["trans_dtime"][:8] <= query.to_date
        ]
        page, following = _page(in_range, query.limit, query.next_page)
        return {
            "rsp_code": RSP_CODE_OK,
            "rsp_msg": "정상 처리되었습니다",
            **({"next_page": following} if following else {}),
            "trans_cnt": len(page),
            "trans_list": page,
        }

    @app.post(ACCOUNT_HOLDER_PATH)
    async def get_account_holder(
        query: AccountHolderRequest,
        authorization: str | None = Header(None),
    ):
        if not is_authorized(authorization):
            return _error(401, RSP_CODE_UNAUTHORIZED, "유효한 접근토큰이 없다")
        if (
            query.org_code != _ACCOUNT_HOLDER["org_code"]
            or query.account_num != _ACCOUNT_HOLDER["account_num"]
        ):
            return _error(404, RSP_CODE_ACCOUNT_NOT_FOUND, "전송요구된 계좌가 아니다")
        return {
            "rsp_code": RSP_CODE_OK,
            "rsp_msg": "정상 처리되었습니다",
            "holder": _ACCOUNT_HOLDER["holder"],
        }

    return app
