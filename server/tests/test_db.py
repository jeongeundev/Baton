"""SQLite 커넥션·스키마 테스트.

증명 대상: 초기화는 몇 번 해도 안전하고, 커넥션 안에서 실패한 쓰기는 흔적을 남기지 않는다.
"""

import sqlite3

import pytest

from server.orchestrator.db import DB_PATH_ENV, connect, get_db_path, init_db

# 스키마는 db.py 한 곳에만 둔다 — 뒤 step 이 자기 테이블을 다른 파일에서 CREATE 하지 않도록
TABLES = {"audit_events", "works", "profiles", "agents", "consents", "mandates"}


def test_db_path_follows_env(tmp_path, monkeypatch):
    monkeypatch.setenv(DB_PATH_ENV, str(tmp_path / "nested" / "baton.db"))

    path = get_db_path()

    assert path == tmp_path / "nested" / "baton.db"
    assert path.parent.is_dir()


def test_init_db_is_idempotent():
    init_db()
    init_db()  # 픽스처가 이미 한 번 호출했다 — 세 번째도 실패하지 않아야 한다

    with connect() as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()

    assert TABLES <= {row["name"] for row in rows}


def test_init_db_migrates_the_global_agent_registry(tmp_path, monkeypatch):
    legacy_path = tmp_path / "legacy.db"
    with sqlite3.connect(legacy_path) as conn:
        conn.executescript(
            """
            CREATE TABLE agents (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, card_url TEXT NOT NULL,
                rpc_url TEXT NOT NULL, skills TEXT NOT NULL, institution TEXT,
                registered_at TEXT NOT NULL, registered_by TEXT NOT NULL
            );
            INSERT INTO agents VALUES (
                'bank-a', '은행A', 'card', 'rpc', '[]', '은행A', 'at', 'seed'
            );
            INSERT INTO agents VALUES (
                'credit-guard', '명의보호', 'card', 'rpc', '[]', '명의보호', 'at', 'corp'
            );
            """
        )
    monkeypatch.setenv(DB_PATH_ENV, str(legacy_path))

    init_db()

    with connect() as conn:
        row = conn.execute("SELECT * FROM agents WHERE id = 'bank-a'").fetchone()
        migrated_corp = conn.execute(
            "SELECT * FROM agents WHERE id = 'credit-guard'"
        ).fetchone()
    assert row is None
    assert migrated_corp is None
    with connect() as conn:
        columns = {item["name"] for item in conn.execute("PRAGMA table_info(agents)")}
    assert "policy" in columns


def test_audit_events_are_indexed_by_session_cursor():
    with connect() as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'audit_events'"
        ).fetchall()

    assert rows, "세션별 커서 조회(SSE)가 인덱스 없이 전체 스캔이 되면 안 된다"


def test_rows_are_read_by_column_name():
    with connect() as conn:
        row = conn.execute("SELECT 1 AS answer").fetchone()

    assert row["answer"] == 1


def test_foreign_keys_pragma_is_on():
    with connect() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_exception_inside_connect_rolls_back():
    with pytest.raises(RuntimeError):
        with connect() as conn:
            conn.execute(
                "INSERT INTO audit_events (session_id, occurred_at, actor, type, detail)"
                " VALUES ('s-1', '2026-08-22T11:00:00+09:00', 'hub', 'routed', '{}')"
            )
            raise RuntimeError("쓰기 도중 실패")

    with connect() as conn:
        left = conn.execute("SELECT COUNT(*) AS n FROM audit_events").fetchone()["n"]

    assert left == 0
