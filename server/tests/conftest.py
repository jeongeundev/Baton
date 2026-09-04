"""테스트 공통 픽스처와 수집 훅.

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


@pytest.fixture(autouse=True)
def reset_agent_demo_state():
    """에이전트가 실제로 바꾸는 상태(자동이체 등)를 테스트마다 처음으로 되돌린다.

    상태는 프로세스 전역이라 리셋하지 않으면 앞 테스트의 해지 결과를 다음 테스트가 본다.
    """
    from server.agents import bank_a, bank_b

    bank_a.reset_demo_state()
    bank_b.reset_demo_state()


def pytest_configure(config):
    """루트 pyproject.toml 과 같은 live 마커를 등록한다.

    rootdir 이 server/ 로 잡히면 루트 설정을 읽지 않아 마커가 미등록 상태가 된다.
    """
    config.addinivalue_line(
        "markers", "live: 실제 Anthropic API 를 호출한다 (유료). 기본 실행에서 제외된다"
    )


def pytest_collection_modifyitems(config, items):
    """-m 을 주지 않은 기본 실행에서는 live 를 건너뛴다.

    루트 pyproject.toml 의 `addopts = "-m 'not live'"` 는 rootdir 이 루트일 때만 걸린다.
    `pytest server/tests/...` 처럼 경로를 주면 server/pyproject.toml 이 configfile 이 되어
    그 가드가 사라지므로, 여기서 실행 경로와 무관하게 유료 호출을 막는다.
    """
    if config.option.markexpr:
        return
    skip_live = pytest.mark.skip(reason="유료 호출 — `pytest -m live` 로만 실행한다")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)
