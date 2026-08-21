"""LLM 헬퍼 테스트.

증명 대상:
1. ANTHROPIC_API_KEY 가 없어도 import 와 앱 생성이 성공한다 — 키 부재로 서버가 죽으면
   이후 step 의 통합 테스트와 CI 가 전부 막힌다.
2. 실제 호출이 일어날 때만 명확한 에러가 난다.
3. 호출은 ADR-003 이 정한 모델로, 스키마가 강제된 JSON 으로만 나간다.

실제 Anthropic API 는 호출하지 않는다 (비용·네트워크 의존·비결정성).
"""

from types import SimpleNamespace

import pytest

from server.agents.common import llm

BASE_URL = "http://agent.test"


@pytest.fixture(autouse=True)
def _no_api_key(monkeypatch):
    """키가 없는 환경을 기본값으로 두고, 캐시된 클라이언트도 지운다."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(llm, "_client", None)


class _FakeMessages:
    def __init__(self, text: str):
        self._text = text
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=self._text)]
        )


def _fake_client(monkeypatch, text: str) -> _FakeMessages:
    messages = _FakeMessages(text)
    monkeypatch.setattr(llm, "_client", SimpleNamespace(messages=messages))
    return messages


SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string"}},
    "required": ["verdict"],
    "additionalProperties": False,
}


def test_agent_modules_import_without_api_key():
    """키 없이도 에이전트 모듈 import 가 성공한다."""
    from server.agents import bank_a, bank_b, fss_relief  # noqa: F401


def test_agent_apps_build_without_api_key():
    """키 없이도 서버 기동(앱 생성)이 성공한다."""
    from server.agents import bank_a, bank_b, fss_relief

    for module in (bank_a, bank_b, fss_relief):
        assert module.create_app(base_url=BASE_URL) is not None


def test_get_client_raises_only_when_called():
    with pytest.raises(RuntimeError) as exc:
        llm.get_client()

    assert "ANTHROPIC_API_KEY" in str(exc.value)


async def test_ask_structured_raises_without_api_key():
    with pytest.raises(RuntimeError):
        await llm.ask_structured(system="s", user="u", schema=SCHEMA)


def test_client_is_built_lazily_and_reused(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    built: list[str] = []

    class _FakeAsyncAnthropic:
        def __init__(self, *, api_key: str):
            built.append(api_key)

    monkeypatch.setattr(llm.anthropic, "AsyncAnthropic", _FakeAsyncAnthropic)

    first = llm.get_client()
    second = llm.get_client()

    assert first is second
    assert built == ["sk-test"]


async def test_ask_structured_uses_adr_model_and_forced_schema(monkeypatch):
    messages = _fake_client(monkeypatch, '{"verdict": "이상거래"}')

    result = await llm.ask_structured(system="너는 은행이다", user="판정하라", schema=SCHEMA)

    assert result == {"verdict": "이상거래"}
    (call,) = messages.calls
    assert call["model"] == "claude-opus-5"  # ADR-003
    assert call["system"] == "너는 은행이다"
    assert call["messages"] == [{"role": "user", "content": "판정하라"}]
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}


async def test_ask_structured_rejects_response_without_text(monkeypatch):
    """텍스트 블록이 없으면 조용히 빈 값을 흘리지 않고 실패한다."""
    monkeypatch.setattr(
        llm, "_client", SimpleNamespace(messages=SimpleNamespace(
            create=_thinking_only_response))
    )

    with pytest.raises(ValueError):
        await llm.ask_structured(system="s", user="u", schema=SCHEMA)


async def _thinking_only_response(**kwargs):
    return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking="...")])
