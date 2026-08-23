"""main.py 기능 테스트는 각 전용 test_*_api.py와 test_events_sse.py에 둔다."""

from server.orchestrator.main import create_orchestrator_app


def test_orchestrator_app_is_created():
    assert create_orchestrator_app().title == "Baton 오케스트레이터"
