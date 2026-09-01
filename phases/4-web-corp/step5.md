# Step 5: corp-workflow

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙
- `/docs/PRD.md` — "심사자 여정" 1·7번, "셀프 데모 온보딩: 심사자 30초 내 착수"
- `/docs/adr/README.md` — **ADR-011(사용자 보드와 기업 요청함은 같은 스트림의 두 관점)**, ADR-008
- `/docs/UI_GUIDE.md`
- `/web/src/components/CorpConsole.tsx` — step 1 의 셸. 탭 전환 함수와 공통 상태가 여기 있다
- `/web/src/components/AgentRegistry.tsx` — step 2
- `/web/src/components/RequestInbox.tsx` — step 3
- `/web/src/components/CorpStats.tsx` — step 4
- `/web/src/components/Inbox.tsx` — **사용자 화면의 인박스.** 이 step 이 만드는 것은 그것의 기업 관점 짝이다. 톤과 구조를 참고하라
- `/web/src/types/api.ts` — `RegisteredAgent`, `CompanyRequest`, `AuditEvent`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

기업 콘솔 상단에 **사람이 할 일을 보여주는 4단계 워크플로우 스트립**을 만든다. 감사 이벤트 수십 줄을 나열하는 대신, 기업 담당자가 실제로 하는 행동 두 가지(등록·접수 확인)와 그 사이의 자동 단계를 접어서 보여준다.

기업 콘솔에 들어온 심사자가 "지금 내가 뭘 해야 하지"의 답을 즉시 보게 하는 것이 목적이다.

### 1. `web/src/components/CorpWorkflow.tsx` 생성

```tsx
export default function CorpWorkflow({
  agents,
  requests,
  events,
  onOpenTab,
}: {
  agents: RegisteredAgent[];
  requests: CompanyRequest[];
  events: AuditEvent[];
  onOpenTab: (tab: ...) => void;   // step 1 의 탭 전환 함수
}): ReactElement
```

props 이름과 탭 식별자는 step 1 의 `CorpConsole` 이 실제로 쓰는 것에 맞춰라.

**4단계와 각 단계의 상태 판정 (서버 데이터에서만 파생한다)**

| 단계 | 무엇 | 사람이 하나 | 완료 판정 |
|---|---|---|---|
| ① 에이전트 등록 | 기관 에이전트를 허브에 등록 | 예 | `agents` 중 `scope === "session"` 인 항목이 하나라도 있으면 완료 |
| ② 요청 도착 | 사용자가 위임하면 요청이 도착 | 아니오 (자동) | `requests.length > 0` 이면 완료, 건수를 함께 표시 |
| ③ 접수 확인 | 도착한 요청을 접수 처리 | 예 | 남은 건수 = `requests` 중 `result_type === null` 이고 `status !== "confirmed"` 인 것. 0 이면 완료 |
| ④ 사용자 상태 환류 | 접수 확인이 사용자 Work 를 갱신 | 아니오 (자동) | ③이 완료이고 `requests.length > 0` 이면 완료 |

- ①의 완료 판정에 `scope === "session"` 을 쓰는 이유: seed 3종(은행A·은행B·금감원)은 전역 등록이라 심사자가 아무것도 하지 않아도 목록에 있다. 심사자가 **직접 한 행동**만 완료로 세어야 단계가 거짓말을 하지 않는다
- 각 단계는 세 상태 중 하나로 표시한다: **완료** / **지금 할 일**(사람이 해야 하고 아직 미완) / **대기**(앞 단계가 안 끝났거나 자동 단계)
- "지금 할 일"은 하나만 강조한다 — 사람이 할 단계(①③) 중 미완인 첫 번째
- 사람이 하는 단계(①③)를 누르면 `onOpenTab` 으로 해당 탭(등록/요청함)으로 이동한다. 자동 단계(②④)는 클릭 대상이 아니다
- ①이 완료면 어느 에이전트를 등록했는지(이름), ②③은 건수를 함께 보여준다

**금지되는 구현**: 진행률을 하드코딩하거나(예: 단계 수로 나눈 퍼센트를 화면 상태와 무관하게 계산), 단계 완료 여부를 컴포넌트 자체 상태로 기억하지 마라. 모든 상태는 매 렌더에서 `agents`·`requests` 로부터 다시 계산한다. 새로고침해도 같은 화면이 나와야 한다.

### 2. `CorpConsole.tsx` 에 삽입

- 기관 선택기 아래, 탭 위에 `CorpWorkflow` 를 상시 렌더한다 (어느 탭에 있든 보인다)
- `agents` 와 `requests` 는 step 1·3 에서 이미 `CorpConsole` 이 들고 있는 상태다. 그대로 넘겨라 — 이 컴포넌트는 fetch 를 하지 않는다
- 세션이 없어 안내 카드를 보여주는 상태에서는 스트립도 렌더하지 않는다

### 3. 테스트 `web/src/components/CorpWorkflow.test.tsx`

- 세션 등록 에이전트가 없으면 ①이 "지금 할 일"이고, 누르면 등록 탭으로 이동한다
- `scope: "session"` 에이전트가 있으면 ①이 완료로 표시된다 (seed 전역 에이전트만 있을 때는 완료가 아니다)
- 미확인 요청이 있으면 ③이 "지금 할 일"이고 남은 건수를 표시한다
- `result_type` 이 있는 요청은 ③의 남은 건수에 세지 않는다
- 모든 요청이 `confirmed` 면 ③·④가 완료로 표시된다

## Acceptance Criteria

```bash
cd web && npm run build && npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 단계 상태가 전부 서버 데이터에서 파생되는가? 컴포넌트가 진행 상태를 자체 기억하지 않는가?
   - 같은 데이터를 두 곳에서 중복 조회하지 않는가?
   - `CorpWorkflow` 가 자체 fetch 를 하지 않고 props 만 쓰는가?
   - UI_GUIDE 안티패턴(글로우·그라데이션·보라 계열)을 쓰지 않았는가? 진행 표시는 정적 뱃지 + 스피너 1종만 허용된다
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/4-web-corp/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 단계 완료 여부를 localStorage 나 컴포넌트 상태에 저장하지 마라. 이유: 서버 상태와 어긋나는 순간 화면이 거짓말을 한다.
- seed 로 등록된 전역 에이전트를 ①의 완료 근거로 세지 마라. 이유: 심사자가 아무것도 하지 않았는데 "등록 완료"가 되면 ADR-008 의 등록 효과 증명이 무너진다.
- 4단계를 애니메이션 진행 바로 만들지 마라. 이유: UI_GUIDE 가 허용하는 것은 fade-in 과 스피너 1종뿐이다.
- 없는 단계를 지어내 붙이지 마라(정산·SLA·알림 등). 이유: 기업 측 범위는 등록·요청함·확인·현황까지다 (ADR-011).
- `server/` 아래 어떤 파일도 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라
