"""Agent Card 빌더 테스트.

증명 대상: 카드가 선언하는 url 은 레지스트리에 저장돼 오케스트레이터가 그대로 해석하는 값이다.
절대 URL 이어야 "실서비스 전환 = 레지스트리 URL 교체"(ADR-007)가 성립한다.
"""

import pytest
from a2a.types import AgentSkill

from server.agents.common.card import build_agent_card

SKILLS = [
    AgentSkill(
        id="echo",
        name="에코",
        description="받은 값을 그대로 돌려준다",
        tags=["test"],
    )
]


def _card(**overrides):
    params = {
        "name": "더미 에이전트",
        "description": "골격 검증용",
        "base_url": "http://localhost:8000",
        "mount_path": "/agents/dummy",
        "skills": SKILLS,
    }
    params.update(overrides)
    return build_agent_card(**params)


def test_card_url_is_absolute():
    url = _card().supported_interfaces[0].url

    assert url.startswith("http://localhost:8000/agents/dummy")


def test_card_url_normalizes_slashes():
    """base_url 의 끝 슬래시 유무와 무관하게 같은 URL 이 나온다."""
    sloppy = _card(base_url="http://localhost:8000/", mount_path="agents/dummy")

    assert sloppy.supported_interfaces[0].url == _card().supported_interfaces[0].url


def test_relative_base_url_is_rejected():
    with pytest.raises(ValueError):
        _card(base_url="/agents")


def test_card_declares_only_given_skills():
    assert [skill.id for skill in _card().skills] == ["echo"]


def test_card_declares_jsonrpc_binding():
    """카드는 서버가 실제로 여는 전송 방식만 광고한다 (ADR-001)."""
    assert _card().supported_interfaces[0].protocol_binding == "JSONRPC"


def test_demo_scope_features_are_off():
    """데모에 불필요한 A2A 기능(push notification 등)은 켜지 않는다 (ADR-001 트레이드오프)."""
    capabilities = _card().capabilities

    assert capabilities.push_notifications is False
    assert capabilities.streaming is False
