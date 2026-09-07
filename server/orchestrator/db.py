"""SQLite 커넥션과 스키마 — 이 프로젝트의 테이블 정의는 이 파일 한 곳에만 있다.

의존성 없이 영속 기록을 남기는 최소 구성이다 (ADR-005). ORM·마이그레이션 도구는 쓰지 않는다.
커넥션은 호출마다 열고 닫는다 — 전역 커넥션은 데모 트래픽에서 이득이 없고
asyncio 이벤트 루프와 스레드 경계 문제만 만든다.
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from os import environ
from pathlib import Path
from typing import Iterator

DB_PATH_ENV = "BATON_DB_PATH"
DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "baton.db"


# 시각 컬럼은 전부 이 형식의 ISO8601 문자열이다 — 모듈마다 다른 포맷을 쓰면 정렬·비교가 어긋난다
def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def get_db_path() -> Path:
    path = Path(environ.get(DB_PATH_ENV) or DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """커넥션 1개를 열고, 정상 종료 시 커밋 / 예외 시 롤백한다."""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id         TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    llm_calls  INTEGER NOT NULL DEFAULT 0,
    execution_state TEXT NOT NULL DEFAULT 'idle'
);

CREATE TABLE IF NOT EXISTS audit_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    actor       TEXT NOT NULL,
    type        TEXT NOT NULL,
    work_id     TEXT,
    detail      TEXT NOT NULL
);

-- SSE(GET /events)가 세션별로 id 커서를 따라간다
CREATE INDEX IF NOT EXISTS idx_audit_events_session ON audit_events (session_id, id);

CREATE TABLE IF NOT EXISTS works (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    kind       TEXT NOT NULL,
    title      TEXT NOT NULL,
    status     TEXT NOT NULL,
    agent_id   TEXT,
    due_at     TEXT,
    detail     TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS delegations (
    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, work_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL, step_id TEXT NOT NULL, agent_id TEXT NOT NULL,
    capability_id TEXT NOT NULL, a2a_task_id TEXT, a2a_context_id TEXT,
    state TEXT NOT NULL, sent_fields TEXT NOT NULL, blocked_fields TEXT NOT NULL,
    needs TEXT, reply TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_delegations_step
    ON delegations (session_id, workflow_id, step_id);

CREATE TABLE IF NOT EXISTS profiles (
    session_id TEXT PRIMARY KEY,
    nonce      BLOB NOT NULL,
    ciphertext BLOB NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agents (
    id            TEXT NOT NULL,
    name          TEXT NOT NULL,
    card_url      TEXT NOT NULL,
    rpc_url       TEXT NOT NULL,
    skills        TEXT NOT NULL,
    policy        TEXT NOT NULL DEFAULT '{}',
    institution   TEXT,
    registered_at TEXT NOT NULL,
    registered_by TEXT NOT NULL,
    owner_session_id TEXT
);

CREATE TABLE IF NOT EXISTS consents (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    scope      TEXT NOT NULL,
    granted_at TEXT NOT NULL,
    revoked_at TEXT
);

-- 상담 스레드 — 실행 workflow 와 달리 끝이 정해져 있지 않다. 사용자가 목적을 바꾸고
-- 기관을 넣고 빼는 동안 이어지는 대화 하나가 스레드 하나다.
-- capability 하나가 스레드 하나다. "카드 찾아줘"로 시작한 대화에 예적금 AI 가 끼면
-- 조건 어휘가 섞이고 비교의 기준도 사라진다. 영역이 바뀌면 새 목적으로 다시 시작한다.
CREATE TABLE IF NOT EXISTS consult_threads (
    id            TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL,
    capability_id TEXT NOT NULL DEFAULT '',
    agent_ids     TEXT NOT NULL,
    constraints   TEXT NOT NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consult_turns (
    id         TEXT PRIMARY KEY,
    thread_id  TEXT NOT NULL,
    session_id TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    message    TEXT NOT NULL,
    plan       TEXT NOT NULL,
    responses  TEXT NOT NULL,
    comparison TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_consult_turns_thread ON consult_turns (thread_id, seq);

CREATE TABLE IF NOT EXISTS mandates (
    id         TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    scope      TEXT NOT NULL,
    issued_at  TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    signature  TEXT NOT NULL,
    revoked_at TEXT
);
"""


def init_db() -> None:
    """스키마를 만든다. 여러 번 호출해도 안전하다."""
    with connect() as conn:
        conn.executescript(SCHEMA)
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
        if "execution_state" not in columns:
            conn.execute(
                "ALTER TABLE sessions ADD COLUMN execution_state TEXT NOT NULL DEFAULT 'idle'"
            )
        work_columns = {row["name"] for row in conn.execute("PRAGMA table_info(works)")}
        if "workflow_id" not in work_columns:
            conn.execute("ALTER TABLE works ADD COLUMN workflow_id TEXT")
        consult_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(consult_threads)")
        }
        if consult_columns and "capability_id" not in consult_columns:
            conn.execute(
                "ALTER TABLE consult_threads ADD COLUMN capability_id TEXT NOT NULL DEFAULT ''"
            )
            # 영역 구분이 없던 시절의 스레드는 이어받지 않는다 — 조건 어휘가 어느 영역의
            # 것인지 알 수 없는 대화를 되살리는 편이 오히려 위험하다.
            conn.execute("DELETE FROM consult_turns")
            conn.execute("DELETE FROM consult_threads")
        agent_columns = {row["name"] for row in conn.execute("PRAGMA table_info(agents)")}
        if "owner_session_id" not in agent_columns:
            # 기존 전역 레지스트리는 seed 로 간주한다. SQLite 는 기본 키 제거를 지원하지
            # 않으므로 기존 테이블을 보존한 채 새 테이블로 복사한다.
            conn.executescript(
                """
                ALTER TABLE agents RENAME TO agents_legacy;
                CREATE TABLE agents (
                    id TEXT NOT NULL, name TEXT NOT NULL, card_url TEXT NOT NULL,
                    rpc_url TEXT NOT NULL, skills TEXT NOT NULL, institution TEXT,
                    registered_at TEXT NOT NULL, registered_by TEXT NOT NULL,
                    owner_session_id TEXT
                );
                INSERT INTO agents
                    (id, name, card_url, rpc_url, skills, institution, registered_at,
                     registered_by, owner_session_id)
                SELECT id, name, card_url, rpc_url, skills, institution, registered_at,
                       registered_by, NULL
                FROM agents_legacy
                WHERE registered_by = 'seed';
                """
            )
        if "policy" not in agent_columns:
            conn.execute("ALTER TABLE agents ADD COLUMN policy TEXT NOT NULL DEFAULT '{}'")
            # 정책 도입 전 등록된 행은 새 등록 심사를 통과한 적이 없으므로 보존하지 않는다.
            conn.execute("DELETE FROM agents")
        conn.executescript(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_agents_global_id
                ON agents (id) WHERE owner_session_id IS NULL;
            CREATE UNIQUE INDEX IF NOT EXISTS idx_agents_session_id
                ON agents (owner_session_id, id) WHERE owner_session_id IS NOT NULL;
            """
        )
