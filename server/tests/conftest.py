"""테스트 공통 픽스처.

모든 테스트는 tmp_path 의 빈 DB 에서 시작한다 — 테스트가 개발자의 실제 DB(server/data/baton.db)를
건드리면 감사 로그가 오염되고, 테스트끼리도 앞선 테스트가 남긴 이벤트를 보게 된다.
"""

import pytest

from server.orchestrator.db import DB_PATH_ENV, init_db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """DB 경로를 테스트별 임시 파일로 돌리고 스키마를 만든다."""
    monkeypatch.setenv(DB_PATH_ENV, str(tmp_path / "baton.db"))
    init_db()
