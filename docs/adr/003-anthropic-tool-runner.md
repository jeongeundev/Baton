# ADR-003: LLM은 Claude API `claude-opus-5` + SDK Tool Runner

- Status: Accepted

## 결정

오케스트레이터 brain의 사용자 질문 답변과 대응 플랜 종합은 Anthropic Python SDK의 tool runner로 구현하고 모델은 `claude-opus-5`로 한다. brain에 노출하는 도구는 세션 범위의 진단 카드·Work·감사 이벤트·등록 에이전트 조회뿐이며 모두 읽기 전용이다. 라우팅·웨이브·중계·동의·위임장·최소화·상태 전이는 결정론적 코드가 담당하고 brain은 그 실행 모듈을 import하지 않는다. LangGraph 등 별도 프레임워크는 도입하지 않는다.

## 이유

자연어 질문과 종합에 필요한 것은 읽기 도구 호출 루프이며 SDK가 제공한다. 실행 안전장치는 [ADR-006](006-deterministic-consent-mandate.md)의 결정론적 코드 강제와 역할을 분리해야 에이전트 응답에 지시문이 섞여도 실행 경로에 닿지 않는다. 프레임워크 추가는 데모 규모에서 순수 비용이다.

## 트레이드오프

그래프형 워크플로우 확장성을 포기한다. 데모 범위에서는 불필요하다.
