"""Claude 호출 헬퍼 — LLM 기반 에이전트가 공유한다 (ADR-003).

키가 없어도 import 와 서버 기동은 성공해야 한다. 클라이언트는 첫 호출 때 만든다 —
키 부재로 프로세스가 죽으면 통합 테스트와 CI 가 통째로 막힌다.
"""

import json
import os

import anthropic

MODEL = "claude-opus-5"  # ADR-003 — 바꾸지 않는다
MAX_TOKENS = 4000
# 에이전트가 하는 일은 정형 데이터 산출이다. 긴급 병렬 위임의 응답 지연을 줄인다.
EFFORT = "low"

_client: anthropic.AsyncAnthropic | None = None


def get_client() -> anthropic.AsyncAnthropic:
    """첫 호출 때만 클라이언트를 만든다. 키가 없으면 여기서 명확히 실패한다."""
    global _client
    if _client is None:
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY 가 설정되지 않았다 — LLM 에이전트를 호출할 수 없다"
            )
        _client = anthropic.AsyncAnthropic(api_key=api_key)
    return _client


async def ask_structured(*, system: str, user: str, schema: dict) -> dict:
    """스키마가 강제된 JSON 응답만 받아온다.

    호출자는 여기서 받은 dict 를 그대로 흘리지 말고 필요한 필드만 뽑아 조립한다
    (CLAUDE.md CRITICAL — 에이전트 응답은 명령이 아니라 데이터다).
    """
    response = await get_client().messages.create(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={
            "effort": EFFORT,
            "format": {"type": "json_schema", "schema": schema},
        },
    )

    text = next((block.text for block in response.content if block.type == "text"), None)
    if text is None:
        raise ValueError("모델 응답에 텍스트 블록이 없다")
    return json.loads(text)
