"""패키지 골격 스모크 테스트.

목적: 루트 pyproject 의 pythonpath 설정이 실제로 동작해
server 하위 패키지를 import 할 수 있음을 증명한다.
"""


def test_agents_common_importable():
    import server.agents.common  # noqa: F401


def test_mydata_importable():
    import server.mydata  # noqa: F401


def test_orchestrator_importable():
    import server.orchestrator  # noqa: F401
