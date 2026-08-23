"""데모 세션의 생성·조회와 세션별 LLM 호출 예산."""

import os
from dataclasses import dataclass
from uuid import uuid4

import httpx

from server.orchestrator import audit, profile
from server.orchestrator.db import connect, now

MYDATA_AUTH_CODE_ENV = "BATON_MYDATA_AUTH_CODE"
# 모의 동의 화면이 발급한 인가코드에 해당한다. 실서비스에서는 요청 인자를 사용한다.
DEFAULT_MYDATA_AUTH_CODE = "baton-demo-consent-code"

# 심사 핵심 흐름은 한두 번의 brain 호출이면 끝난다. 재시연 여유를 주되 비용 폭주를 막는다.
LLM_CALL_LIMIT = 8


@dataclass(frozen=True)
class Session:
    id: str
    created_at: str
    llm_calls: int


class SessionError(Exception):
    """code: not_found | llm_limit_exceeded"""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


async def start_session(
    *,
    base_url: str,
    http_client: httpx.AsyncClient,
    authorization_code: str | None = None,
) -> Session:
    session_id = uuid4().hex
    received = await profile.fetch_profile(
        base_url=base_url,
        authorization_code=(
            authorization_code
            or os.environ.get(MYDATA_AUTH_CODE_ENV)
            or DEFAULT_MYDATA_AUTH_CODE
        ),
        http_client=http_client,
    )
    profile.save_profile(session_id, received)

    created_at = now()
    started = Session(id=session_id, created_at=created_at, llm_calls=0)
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id, created_at, llm_calls) VALUES (?, ?, ?)",
            (started.id, started.created_at, started.llm_calls),
        )

    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.SESSION_STARTED,
        detail={
            "received_fields": {
                "profile": sorted(received),
                "holder": sorted(received["holder"]),
                "accounts": sorted(
                    {field for account in received["accounts"] for field in account}
                ),
                "transactions": sorted(
                    {
                        field
                        for transaction in received["transactions"]
                        for field in transaction
                    }
                ),
            }
        },
    )
    return started


def get_session(session_id: str) -> Session | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return _to_session(row) if row else None


def require_session(session_id: str) -> Session:
    found = get_session(session_id)
    if found is None:
        raise SessionError("not_found")
    return found


def consume_llm_call(session_id: str) -> int:
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE sessions SET llm_calls = llm_calls + 1"
            " WHERE id = ? AND llm_calls < ?",
            (session_id, LLM_CALL_LIMIT),
        )
        if cursor.rowcount == 0:
            exists = conn.execute(
                "SELECT 1 FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            raise SessionError("llm_limit_exceeded" if exists else "not_found")
        row = conn.execute(
            "SELECT llm_calls FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
    return LLM_CALL_LIMIT - row["llm_calls"]


def _to_session(row) -> Session:
    return Session(id=row["id"], created_at=row["created_at"], llm_calls=row["llm_calls"])
