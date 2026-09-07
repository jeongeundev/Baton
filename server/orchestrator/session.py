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

# 상담 협업은 한 턴에 라우팅 1회 + 종합 1회를 쓴다. 심사자가 후속 질문을 충분히 이어갈 수
# 있어야 하므로 예산을 턴 기준으로 잡는다(약 20턴). 카드 상담 AI 자신의 호출은 각 기관의
# 몫이라 이 예산에 잡히지 않는다.
LLM_CALL_LIMIT = 40


@dataclass(frozen=True)
class Session:
    id: str
    created_at: str
    llm_calls: int
    execution_state: str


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
    with_profile: bool = True,
) -> Session:
    """세션 하나를 연다.

    with_profile=False 는 마이데이터를 받지 않는 세션이다. 상담 협업은 사용자가 스스로 말한
    목적만으로 성립하므로, 상담만 하러 온 사용자의 계좌·거래를 허브가 쥐고 있을 이유가 없다.
    실행 workflow 는 프로필 진단에서 출발하므로 그쪽 진입만 True 로 연다.
    """
    session_id = uuid4().hex
    received = None
    if with_profile:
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
    started = Session(
        id=session_id, created_at=created_at, llm_calls=0, execution_state="idle"
    )
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (id, created_at, llm_calls) VALUES (?, ?, ?)",
            (started.id, started.created_at, started.llm_calls),
        )

    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.SESSION_STARTED,
        detail={"received_fields": _received_fields(received)},
    )
    return started


def _received_fields(received: dict | None) -> dict | None:
    """마이데이터를 받지 않은 세션은 받은 필드도 없다 — 감사에 그 사실이 남는다."""
    if received is None:
        return None
    return {
        "profile": sorted(received),
        "holder": sorted(received["holder"]),
        "accounts": sorted({field for account in received["accounts"] for field in account}),
        "transactions": sorted(
            {field for transaction in received["transactions"] for field in transaction}
        ),
    }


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


def acquire_execution(session_id: str) -> bool:
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE sessions SET execution_state = 'running'"
            " WHERE id = ? AND execution_state IN ('idle', 'waiting_input')",
            (session_id,),
        )
    return cursor.rowcount == 1


def pause_execution(session_id: str) -> None:
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE sessions SET execution_state = 'waiting_input'"
            " WHERE id = ? AND execution_state = 'running'",
            (session_id,),
        )
    if cursor.rowcount != 1:
        raise ValueError("running 상태의 세션만 입력 대기로 전환할 수 있다")


def finish_execution(session_id: str, state: str) -> None:
    if state not in {"completed", "failed"}:
        raise ValueError(f"종료 실행 상태가 아니다: {state}")
    with connect() as conn:
        conn.execute(
            "UPDATE sessions SET execution_state = ? WHERE id = ? AND execution_state = 'running'",
            (state, session_id),
        )


def get_execution_state(session_id: str) -> str:
    return require_session(session_id).execution_state


def _to_session(row) -> Session:
    return Session(
        id=row["id"],
        created_at=row["created_at"],
        llm_calls=row["llm_calls"],
        execution_state=row["execution_state"],
    )
