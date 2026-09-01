# ADR-015: MVP는 기관 Agent 위임 실행 네트워크 — Capability Discovery·A2A Task Lifecycle·기관 정책

- Status: Accepted

## 결정

routing 플레이북의 에이전트 이름 하드코딩을 없애고, workflow는 **capability**(Baton이 공개하는 skill id 규격)만 요구하며 레지스트리가 그 capability를 광고하는 인증 기관을 탐색한다. 실행 중에 확정되는 기관(예: 은행A가 지목한 입금은행)은 앞 step 응답 값으로 바인딩해 그 시점에 발견한다. 위임은 단발 `message/send`가 아니라 A2A **Task lifecycle**(`SUBMITTED → WORKING → INPUT_REQUIRED | COMPLETED | FAILED`)로 열고, `INPUT_REQUIRED`는 사용자 추가 동의 후 같은 `task_id`로 재개한다. 최소화·중계의 필드 범위는 허브 하드코딩(`minimize.AGENT_FIELD_SCOPES`, `dispatch.RELAYED_FIELDS`)이 아니라 기관이 Agent Card의 A2A data-only 확장(`https://baton.dev/ext/data-policy/v1`)으로 선언한 `requires / optional / shares`에서 온다. 상세 설계는 [`../AGENT_NETWORK_DESIGN.md`](../AGENT_NETWORK_DESIGN.md).

## 이유

phase 0~5로 배포까지 끝난 코드는 구조적으로 이미 A2A 허브지만 화면은 "사기 대응 절차를 밟는 소비자 앱"으로 읽힌다. 2026-09-01 조사에서 공개 참가작 15개 중 A2A로 기관을 연결하는 구조는 0건이었고, "LLM은 판정하지 않고 룰이 결정한다"는 거의 전원이 내세워 결정론적 안전장치만으로는 차별점이 되지 않았다. 차별점은 기관 간 연결 자체인데, 세 가지가 그것을 가린다: (1) 등록한 새 기관이 플레이북에 이름이 없으면 어떤 Task에도 참여하지 못해 [ADR-013](013-agent-registration-validation.md)의 등록이 각본으로 보인다, (2) A2A를 RPC처럼 써서 기관이 "추가 확인이 필요하다"를 표준으로 말할 길이 없다, (3) 어떤 필드를 넘겨도 되는지를 기관이 아니라 허브가 정한다. 세 gap은 한 축이다 — capability로 발견해야 정책을 기관에서 읽을 수 있고, Task lifecycle이 있어야 `optional` 필드를 `INPUT_REQUIRED`로 요구할 수 있다. 이 구조는 마이데이터가 데이터에 대해 한 것(표준 API·인증 사업자·최소 수집)을 에이전트에 대해 하는 것이며, 주최(금융보안원)의 역할과 맞는다. 표준이 제공하는 것(Task 상태·재개 규칙·확장 메커니즘)과 Baton이 추가하는 것(레지스트리·탐색·동의·위임장·중계·감사)은 설계 문서 §0에서 구분하며, 표준에 없는 것을 표준 기능처럼 만들지 않는다.

## 트레이드오프

`dispatch`가 단발 `asyncio.gather`에서 "실행 가능한 step을 계산해 실행하고 결과를 저장"하는 상태 기계(`advance`)로 바뀐다 — 재개 없이는 `INPUT_REQUIRED`가 성립하지 않아 피할 수 없다. capability 어휘를 Baton이 정하는 것은 열린 생태계보다 규제 표준에 가까운 선택이며 기획서에서 명시적으로 방어한다. 에이전트 쪽 `InMemoryTaskStore`는 서버 재시작 시 재개가 불가능하다 — 단일 컨테이너 데모에서는 허용하고 기능명세서에 적는다. [ADR-014](014-wave-dispatch-relay.md)의 고정 매핑은 workflow step의 `relay` 선언 + 소스 기관의 `shares` 검사로 옮겨지며, 웨이브 병렬 원칙 자체는 유지한다.

## 주의

`AUTH_REQUIRED`는 쓰지 않는다 — 스펙 정의가 authentication이고 우리 동의·위임은 authorization이다. 실행 중 확정되는 step의 동의는 **역할 단위 사전 동의**로 받는다("은행A가 확인한 수취은행에게 지급정지 요청" + 목적 + 필드 범위). 기관 확정 시 정책·capability를 재검증하고 감사에 남기되 추가 승인은 요구하지 않는다(승인 2회 유지, [ADR-006](006-deterministic-consent-mandate.md)). `INPUT_REQUIRED`는 정상 플로우에서 명의보호 에이전트가 실제 업무상 추가 확인 조건으로 반드시 1회 낸다. 정책 선언의 진위는 검증할 수 없다 — 등록 심사(신원)와 사후 감사가 담당한다. [ADR-012](012-fraud-golden-time-scenario.md)의 사기 시나리오는 첫 workflow로 유지하고, 두 번째 workflow(계좌이동)를 추가해 "workflow 파일과 에이전트 스킬·정책 추가만으로 다른 기관 조합이 발견·실행되고 `server/orchestrator/` 나머지 diff가 0"을 검증 기준으로 삼는다. Agent Builder(에이전트 생성기)는 만들지 않는다 — 문제는 생성이 아니라 신뢰와 협업이다.
