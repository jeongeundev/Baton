# Architecture Decision Records

아키텍처적으로 중요한 결정의 기록이다. 새 결정은 하나의 파일로 추가하고 번호를 재사용하지 않는다. 결정을 변경하거나 폐기할 때는 기존 기록을 삭제하지 않고 상태를 `Superseded` 또는 `Deprecated`로 바꾼 뒤 대체 ADR을 연결한다.

## 철학

공모전 데모 최우선. 시연 시나리오 1개(금융사기 골든타임 대응: 진단→착수 동의→병렬 위임→위임 실행→기업 수신)가 끝까지 매끄럽게 돌아가는 것이 목표다. 실서비스 연동·확장성보다 "구조로 주장을 증명"(표준 프로토콜, 규격 호환 어댑터, 결정론적 안전장치)하는 데 집중한다. 차별화의 핵심은 여러 기관 절차의 병렬 실행 장면이다. 마감(9/7 10:00, 이후 수정 불가)이 모든 범위 판단의 상수다.

## 목록

| ADR | 결정 | 상태 |
|---|---|---|
| [001](001-a2a-protocol.md) | 에이전트 간 통신에 A2A 프로토콜 채택 | Accepted |
| [002](002-bilingual-monorepo.md) | 이중 언어 모노레포 | Accepted |
| [003](003-anthropic-tool-runner.md) | LLM은 Claude API와 SDK Tool Runner | Accepted |
| [004](004-split-data-ownership.md) | 데이터 이원화 | Accepted |
| [005](005-sqlite-audit-sse.md) | 감사 로그는 SQLite 단일 파일과 SSE | Accepted |
| [006](006-deterministic-consent-mandate.md) | 동의 게이트와 위임장은 결정론적 코드로 강제 | Accepted |
| [007](007-single-server-container.md) | 단일 서버 컨테이너와 Vercel 배포 | Accepted |
| [008](008-heterogeneous-agents.md) | 이기종 에이전트 혼합 | Accepted |
| [009](009-parallel-emergency-dispatch.md) | 긴급 위임은 병렬 디스패치와 시한 Work | Accepted |
| [010](010-mydata-compatible-api.md) | 모의 마이데이터 서버는 표준 API 규격 호환 | Accepted |
| [011](011-three-role-loop.md) | MVP는 3역할 루프 | Accepted |
| [012](012-fraud-golden-time-scenario.md) | 메인 시나리오는 금융사기 골든타임 대응 | Accepted |
| [013](013-agent-registration-validation.md) | 에이전트 등록은 화이트리스트와 Agent Card 검증 | Accepted |
| [014](014-wave-dispatch-relay.md) | 의존이 있는 위임은 웨이브 병렬과 허브 중계 | Accepted |
| [015](015-agent-delegation-network.md) | MVP는 기관 Agent 위임 실행 네트워크 — Capability Discovery·Task Lifecycle·기관 정책 | Accepted |

## 파일 형식

각 ADR은 제목, 상태, 결정, 이유, 트레이드오프를 기록한다. 필요한 경우 주의사항과 대체 ADR 링크를 추가한다.
