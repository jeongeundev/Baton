"""Agent Card 빌더 — 모든 Baton 에이전트의 카드는 이 함수에서 만들어진다."""

from a2a.types import AgentCapabilities, AgentCard, AgentExtension, AgentInterface, AgentSkill
from a2a.utils.constants import PROTOCOL_VERSION_1_0, TransportProtocol

JSON_MODE = "application/json"


def build_agent_card(
    *,
    name: str,
    description: str,
    base_url: str,
    mount_path: str,
    skills: list[AgentSkill],
    extensions: list[AgentExtension] | None = None,
    version: str = "1.0.0",
) -> AgentCard:
    """에이전트 1개의 Agent Card 를 만든다.

    Args:
        base_url: 서버의 절대 주소 (예: http://localhost:8000). 호출자가 BATON_BASE_URL 에서 읽어 넘긴다.
        mount_path: 오케스트레이터 앱에 이 에이전트가 마운트되는 경로 (예: /agents/bank-a).
    """
    if not base_url.startswith(("http://", "https://")):
        raise ValueError(f"base_url 은 절대 URL 이어야 한다: {base_url!r}")

    # 서브앱은 마운트 경로 끝의 슬래시가 정규 URL 이다 — 슬래시가 없으면 307 로 튕겨 A2A 호출이 실패한다.
    url = f"{base_url.rstrip('/')}/{mount_path.strip('/')}/"

    return AgentCard(
        name=name,
        description=description,
        version=version,
        supported_interfaces=[
            AgentInterface(
                url=url,
                protocol_binding=TransportProtocol.JSONRPC.value,
                protocol_version=PROTOCOL_VERSION_1_0,
            )
        ],
        # 데모에 불필요한 프로토콜 기능은 광고하지도, 열지도 않는다 (ADR-001)
        capabilities=AgentCapabilities(
            streaming=False,
            push_notifications=False,
            extensions=extensions or [],
        ),
        default_input_modes=[JSON_MODE],
        default_output_modes=[JSON_MODE],
        skills=skills,
    )
