"""live 마커 가드 테스트.

루트 `pyproject.toml` 의 `addopts = "-m 'not live'"` 는 rootdir 이 루트일 때만 적용된다.
`pytest server/tests/...` 처럼 경로를 주면 `server/pyproject.toml` 이 configfile 이 되어
그 가드가 통째로 사라진다 — 유료 호출이 열린다. conftest 훅은 실행 경로와 무관하게 막는다.
"""

from types import SimpleNamespace

from server.tests import conftest


class _Item:
    """수집 아이템 대역 — 훅이 쓰는 keywords 와 add_marker 만 갖는다."""

    def __init__(self, *keywords):
        self.keywords = set(keywords)
        self.markers = []

    def add_marker(self, marker):
        self.markers.append(marker)


def _config(markexpr=""):
    return SimpleNamespace(option=SimpleNamespace(markexpr=markexpr))


def test_live_item_is_skipped_when_no_mark_expression_given():
    live, plain = _Item("live"), _Item()

    conftest.pytest_collection_modifyitems(_config(), [live, plain])

    assert [marker.name for marker in live.markers] == ["skip"]
    assert plain.markers == []


def test_live_item_runs_when_mark_expression_selects_it():
    live = _Item("live")

    conftest.pytest_collection_modifyitems(_config("live"), [live])

    assert live.markers == []
