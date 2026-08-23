"""마이데이터 수신과 요약 프로필 보관 — ADR-004 가 코드로 지켜지는 지점.

허브가 보관하는 것은 진단에 필요한 요약뿐이고 상세 금융 데이터는 각 에이전트 안에 남는다.
그래서 이 파일은 server/mydata 의 데이터 파일도, 그 모듈의 상수·함수도 읽지 않는다 —
규격 경로와 필드명을 직접 선언하고 HTTP 로만 대화한다. 그래야 "실전환은 base_url 교체"가
말이 아니라 코드로 증명된다 (ADR-010).

보관은 AES-GCM 암호문뿐이다. 화면에는 masked_profile 이 나가고, 상세가 필요한 진단만
load_profile 로 평문을 본다.
"""

import base64
import json
import logging
import os
from datetime import date, timedelta

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from server.orchestrator import audit
from server.orchestrator.db import connect, now

logger = logging.getLogger(__name__)

# --- 마이데이터 표준 API 규격 (server/mydata 를 import 하지 않는다 — ADR-004) ----------
MYDATA_MOUNT_PATH = "/mydata"
TOKEN_PATH = "/v2/oauth/2.0/token"  # 개별인증-002 접근토큰 발급
ACCOUNTS_PATH = "/v2/bank/accounts"  # 은행-001 계좌 목록 조회
TRANSACTIONS_PATH = "/v2/bank/accounts/deposit/transactions"  # 은행-004 수신계좌 거래내역 조회
ACCOUNT_HOLDER_PATH = "/demo/account-holder"  # 표준에 없는 데모 회원정보 조회 (README 참조)

PAGE_LIMIT = 500  # 규격 최대
RSP_CODE_OK = "00000"

# 수시입출금 계좌 코드. 코드표가 비공개라 값은 데모 임의값이다 (server/mydata/README.md)
DEPOSIT_ACCOUNT_TYPE = "1000"

# 데모 자격증명 — 실서비스에서는 마이데이터 사업자 등록 시 발급받는 값이다.
# 인가코드만 인자로 받는다: 그 값은 사용자의 동의 화면이 그때그때 넘겨주는 것이기 때문이다.
CLIENT_ID = "batondemoclientid"
CLIENT_SECRET = "batondemoclientsecret"
REDIRECT_URI = "http://localhost:3000/mydata/callback"
ORG_CODE = "B010000001"
GRANT_TYPE = "authorization_code"

# 정보제공자 표시명. 계좌 목록 응답에는 기관명이 없고 실서비스라면 종합포털의 기관정보로
# 조회할 값이지만, 데모의 정보제공자는 1곳이라 상수로 둔다.
INSTITUTION_NAME = "은행A"

ENCRYPTION_KEY_ENV = "BATON_ENCRYPTION_KEY"  # base64 인코딩된 32바이트
NONCE_BYTES = 12


class MydataError(Exception):
    """마이데이터 서버가 프로필을 주지 못했다.

    빈 프로필로 대신하지 않는다 — 진단이 조용히 "이상 없음"으로 기울고, 사용자는 받지 못한
    것을 받은 줄 안다.
    """


async def fetch_profile(
    *,
    base_url: str,
    authorization_code: str,
    http_client: httpx.AsyncClient,
    lookback_days: int = 90,
) -> dict:
    """접근토큰 발급 → 계좌 목록 → 신원 → 거래내역으로 요약 프로필을 만든다."""
    root = f"{base_url.rstrip('/')}{MYDATA_MOUNT_PATH}"
    token = await _issue_token(root, authorization_code, http_client)
    accounts = await _list_accounts(root, token, http_client)

    # 거래내역(은행-004)은 수신계좌 API 다 — 전송요구에 동의된 수시입출금 계좌에만 묻는다
    primary = next(
        (
            account
            for account in accounts
            if account["is_consent"] and account["account_type"] == DEPOSIT_ACCOUNT_TYPE
        ),
        None,
    )
    if primary is None:
        raise MydataError("전송요구된 수시입출금 계좌가 없다")
    holder = await _get_account_holder(root, token, http_client, account=primary)

    today = date.today()
    period = {
        "from_date": (today - timedelta(days=lookback_days)).strftime("%Y%m%d"),
        "to_date": today.strftime("%Y%m%d"),
    }
    transactions = await _list_transactions(
        root, token, http_client, account=primary, period=period
    )

    return {
        "org_code": ORG_CODE,
        "institution_name": INSTITUTION_NAME,
        "holder": holder,
        "accounts": [
            {
                "account_num": account["account_num"],
                "prod_name": account["prod_name"],
                "account_type": account["account_type"],
                "account_status": account["account_status"],
                "seqno": account["seqno"],
            }
            for account in accounts
        ],
        "primary_account_num": primary["account_num"],
        "transactions": transactions,
        "period": period,
        "fetched_at": now(),
    }


async def _issue_token(root: str, authorization_code: str, http_client: httpx.AsyncClient) -> str:
    response = await http_client.post(
        f"{root}{TOKEN_PATH}",
        # 규격이 정한 요청 형식은 application/x-www-form-urlencoded 다
        data={
            "org_code": ORG_CODE,
            "grant_type": GRANT_TYPE,
            "code": authorization_code,
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "redirect_uri": REDIRECT_URI,
        },
    )
    # OAuth 2.0 API 는 rsp_code 를 쓰지 않는다 (기본 규격) — 상태코드로 판단한다
    if response.status_code != 200:
        raise MydataError(f"접근토큰 발급 실패: HTTP {response.status_code} {response.text}")
    return response.json()["access_token"]


async def _list_accounts(root: str, token: str, http_client: httpx.AsyncClient) -> list[dict]:
    # 계좌 목록은 한 번에 받는다 — 규격 최대(500)를 넘는 계좌를 가진 사용자는 데모 범위 밖이다
    response = await http_client.get(
        f"{root}{ACCOUNTS_PATH}",
        params={"org_code": ORG_CODE, "limit": PAGE_LIMIT},
        headers=_authorization(token),
    )
    return _payload(response, "계좌 목록 조회")["account_list"]


async def _get_account_holder(
    root: str,
    token: str,
    http_client: httpx.AsyncClient,
    *,
    account: dict,
) -> dict:
    response = await http_client.post(
        f"{root}{ACCOUNT_HOLDER_PATH}",
        json={"org_code": ORG_CODE, "account_num": account["account_num"]},
        headers=_authorization(token),
    )
    return _payload(response, "신원 조회")["holder"]


async def _list_transactions(
    root: str,
    token: str,
    http_client: httpx.AsyncClient,
    *,
    account: dict,
    period: dict,
) -> list[dict]:
    """커서 페이징(next_page)을 끝까지 따라간다 — 한 페이지만 받으면 진단이 일부 거래를 못 본다."""
    transactions: list[dict] = []
    next_page: str | None = None
    while True:
        response = await http_client.post(
            f"{root}{TRANSACTIONS_PATH}",
            json={
                "org_code": ORG_CODE,
                "account_num": account["account_num"],
                "seqno": account["seqno"],
                **period,
                **({"next_page": next_page} if next_page else {}),
                "limit": PAGE_LIMIT,
            },
            headers=_authorization(token),
        )
        body = _payload(response, "거래내역 조회")
        transactions.extend(body["trans_list"])
        next_page = body.get("next_page")  # 마지막 페이지면 미회신
        if not next_page:
            return transactions


def _authorization(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _payload(response: httpx.Response, what: str) -> dict:
    if response.status_code != 200:
        raise MydataError(f"{what} 실패: HTTP {response.status_code}")
    body = response.json()
    if body.get("rsp_code") != RSP_CODE_OK:
        raise MydataError(f"{what} 실패: rsp_code={body.get('rsp_code')} {body.get('rsp_msg')}")
    return body


# --- 암호화 보관 -------------------------------------------------------------

_fallback_key: bytes | None = None


def _encryption_key() -> bytes:
    """환경변수의 키를 쓰고, 없으면 이 프로세스 수명 동안 쓸 키를 1회 만든다.

    키가 없다고 기동을 실패시키지 않는다 — 프로필은 데모 세션 단위 데이터라 다시 받으면 된다.
    대신 재기동 후 기존 레코드를 읽을 수 없다는 사실을 경고로 남긴다.
    """
    configured = os.environ.get(ENCRYPTION_KEY_ENV)
    if configured:
        return base64.b64decode(configured)

    global _fallback_key
    if _fallback_key is None:
        _fallback_key = AESGCM.generate_key(bit_length=256)
        logger.warning(
            "%s 가 없어 임시 키를 생성했다 — 재기동하면 기존 프로필을 복호화할 수 없다",
            ENCRYPTION_KEY_ENV,
        )
    return _fallback_key


def save_profile(session_id: str, profile: dict) -> None:
    """요약 프로필을 암호화해 보관한다 (ADR-010). 같은 세션은 덮어쓴다."""
    nonce = os.urandom(NONCE_BYTES)  # 레코드마다 새로 만든다 — 같은 키에 nonce 재사용은 치명적이다
    ciphertext = AESGCM(_encryption_key()).encrypt(
        nonce,
        json.dumps(profile, ensure_ascii=False).encode(),
        # 암호문을 세션에 묶는다 — 다른 세션의 레코드로 옮겨 붙이면 복호화가 실패한다
        session_id.encode(),
    )

    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO profiles (session_id, nonce, ciphertext, created_at)"
            " VALUES (?, ?, ?, ?)",
            (session_id, nonce, ciphertext, now()),
        )

    # 감사 기록은 여기서 남긴다: 감사 스트림은 세션 단위인데 수신(fetch_profile)은 세션을 모른다.
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.MYDATA_RECEIVED,
        # 값이 아니라 사실만 남긴다 — 감사 로그는 사용자 화면에 그대로 나간다
        detail={
            "institution_name": profile["institution_name"],
            "org_code": profile["org_code"],
            "account_count": len(profile["accounts"]),
            "transaction_count": len(profile["transactions"]),
            "period": profile["period"],
            "received_fields": _received_fields(profile),
        },
    )


def load_profile(session_id: str) -> dict | None:
    """평문 프로필. 상세가 필요한 진단만 이 함수를 쓴다."""
    with connect() as conn:
        row = conn.execute(
            "SELECT nonce, ciphertext FROM profiles WHERE session_id = ?", (session_id,)
        ).fetchone()
    if row is None:
        return None

    plaintext = AESGCM(_encryption_key()).decrypt(
        row["nonce"], row["ciphertext"], session_id.encode()
    )
    return json.loads(plaintext)


def masked_profile(session_id: str) -> dict | None:
    """화면에 나가는 형태 — 허브가 무엇을 갖고 있는지만 보이고 거래 상세는 나가지 않는다."""
    profile = load_profile(session_id)
    if profile is None:
        return None

    return {
        "institution_name": profile["institution_name"],
        "holder": {
            "name": mask_name(profile["holder"]["name"]),
            "birth_date": profile["holder"]["birth_date"].split("-", 1)[0],
            "address": " ".join(profile["holder"]["address"].split()[:2]),
            "phone": mask_phone(profile["holder"]["phone"]),
            "mobile": mask_phone(profile["holder"]["mobile"]),
            "email": mask_email(profile["holder"]["email"]),
        },
        "accounts": [
            {
                "account_num": mask_account_num(account["account_num"]),
                "prod_name": account["prod_name"],
            }
            for account in profile["accounts"]
        ],
        "transaction_count": len(profile["transactions"]),
        "period": profile["period"],
        "fetched_at": profile["fetched_at"],
    }


def mask_account_num(account_num: str) -> str:
    """앞 3 + 뒤 4 만 남긴다. 가릴 자리가 없을 만큼 짧으면 전부 가린다."""
    if len(account_num) <= 7:
        return "*" * len(account_num)
    return f"{account_num[:3]}{'*' * (len(account_num) - 7)}{account_num[-4:]}"


def mask_name(name: str) -> str:
    if len(name) <= 1:
        return "*" * len(name)
    return f"{name[0]}{'*' * (len(name) - 2)}{name[-1]}"


def mask_phone(number: str) -> str:
    head, separator, _ = number.rpartition("-")
    return f"{head}{separator}****" if separator else "*" * len(number)


def mask_email(email: str) -> str:
    local, separator, domain = email.partition("@")
    if not separator:
        return "*" * len(email)
    return f"{local[:1]}{'*' * max(len(local) - 1, 0)}@{domain}"


def _received_fields(profile: dict) -> dict:
    """받은 필드명 목록 — "무엇을 받았는지"는 값 없이 이름만으로 드러난다."""
    return {
        "holder": sorted(profile["holder"]),
        "accounts": sorted({field for account in profile["accounts"] for field in account}),
        "transactions": sorted(
            {field for transaction in profile["transactions"] for field in transaction}
        ),
    }
