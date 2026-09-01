# Step 3: activity-panel

이 task(`3-web-user`)는 Baton 의 **사용자 공간 프론트엔드**를 만든다. 이 step 은 우측 **활동 패널**을
만든다 — 감사 이벤트 SSE 스트림을 실시간으로 받아 "지금 무슨 일이 일어나는지"를 보여주는 화면이다.
PRD 여정 4번(병렬 위임이 눈에 보이는 장면)의 주 무대다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `docs/ARCHITECTURE.md`(데이터 흐름·단일 이벤트 스트림), `docs/adr/README.md`(ADR-005·ADR-009·ADR-014)
- `docs/PRD.md` 심사자 여정 4번, `docs/UI_GUIDE.md`(애니메이션 규칙: 스피너 1종, 점멸 금지)
- `web/src/lib/api.ts` 의 `eventsUrl()`, `web/src/types/api.ts` 의 `AuditEvent` — step 0 산출물
- `web/src/components/SessionWorkspace.tsx` — step 2 가 만든 2단 골격. 우측 빈 박스를 여기서 교체한다
- `server/orchestrator/main.py` 의 `stream_user_events` — SSE 프레임 형식과 커서 규칙
- `server/orchestrator/audit.py` — 이벤트 타입 상수와 `AuditEvent` 필드
- `server/orchestrator/dispatch.py` — `delegation_started`/`delegation_succeeded`/`delegation_failed`/
  `relay_started` 가 각각 `detail` 에 무엇을 담는지
- `server/tests/test_events_sse.py` — 프레임 형식 확인

## 작업

### 1. `web/src/lib/useEvents.ts` — SSE 훅

```ts
export function useEvents(sessionId: string): {
  events: AuditEvent[];        // id 오름차순, 중복 제거됨
  connected: boolean;
};
```

지켜야 할 것:

- **URL 에 `since_id` 쿼리를 붙이지 마라.** 서버는 `since_id` 가 없으면 `Last-Event-ID` 헤더를 커서로
  쓴다. 최초 연결은 커서가 0 이라 **전체 이벤트가 재생되고**, 브라우저가 자동 재연결할 때는
  `Last-Event-ID` 로 끊긴 지점부터 이어받는다. `since_id=0` 을 박아두면 재연결마다 전부 다시 받는다.
- 서버는 프레임에 `event: <type>` 을 넣는다 — **`onmessage` 는 호출되지 않는다.** 아래 타입 전부에
  `addEventListener` 를 달아라(`audit.py` 상수와 일치해야 한다):
  `session_started`, `mydata_received`, `diagnosed`, `work_created`, `work_updated`,
  `agent_registered`, `agent_registration_rejected`, `routed`, `consent_granted`, `consent_revoked`,
  `consent_denied`, `field_blocked`, `mandate_issued`, `mandate_revoked`, `mandate_rejected`,
  `delegation_started`, `delegation_succeeded`, `delegation_failed`, `relay_started`,
  `deadline_basis_unreadable`, `flow_failed`
- **`id` 기준으로 중복을 제거하라.** 재연결·전체 재생으로 같은 이벤트가 두 번 올 수 있다.
- `useEffect` cleanup 에서 반드시 `close()` 한다. React StrictMode 는 개발 중 이펙트를 두 번 실행한다 —
  닫지 않으면 연결이 쌓인다.
- 서버는 15초마다 `: heartbeat` 주석을 보낸다. 주석은 이벤트로 오지 않으니 따로 처리할 것이 없다.

### 2. `web/src/lib/event-labels.ts`

```ts
export function eventLabel(event: AuditEvent): string;   // 한 줄 한국어 라벨
export function actorLabel(actor: string): string;       // "user"|"hub"|"corp"|"agent:<id>"
export function agentName(agentId: string): string;      // "bank-a" → "은행A" 등
```

라벨 예시(그대로 쓰거나 다듬어라): `routed` → "대응할 기관 선별", `consent_granted` → "착수 동의 승인",
`field_blocked` → "동의 범위 밖 필드 차단", `mandate_issued` → "위임장 발급",
`delegation_started` → "위임 시작", `relay_started` → "접수번호 중계(바통)",
`delegation_succeeded` → "접수 완료", `delegation_failed` → "위임 실패".

**모르는 타입이 오면 타입 문자열을 그대로 보여라** — 조용히 버리지 마라. 이유: 감사 로그의 증거력은
"전부 보인다"에서 나온다.

`agentName` 의 한국어 이름은 하드코딩해도 된다(`bank-a`=은행A, `bank-b`=은행B, `fss-relief`=금감원 피해구제,
`credit-guard`=명의보호). 단 **없는 id 가 오면 id 를 그대로 보여준다** — 심사자가 새 에이전트를 등록할 수 있다.

### 3. `web/src/components/ActivityPanel.tsx`

```tsx
export function ActivityPanel({ sessionId }: { sessionId: string }): JSX.Element;
```

두 부분으로 나눈다:

**(a) 기관별 진행** — `delegation_started` 로 행을 열고 `delegation_succeeded`/`delegation_failed` 로 닫는다.
각 행: 기관 이름 배지 · 웨이브(`detail.wave`) · 상태 · 경과 시간 · 접수번호(있으면).
- **진행 중 경과 시간은 클라이언트에서 잰다** (해당 이벤트를 받은 시각 기준, 1초 간격 갱신).
  완료된 행은 **서버가 준 `detail.elapsed_ms` 를 그대로 표시한다.** 이유: 서버·브라우저 시계가 다르면
  서버 `occurred_at` 으로 뺀 값이 음수가 될 수 있다.
- `relay_started` 는 "은행A → 은행B 접수번호 중계" 로 두 행 사이에 표시한다. ADR-014 의 바통 장면이
  화면에서 보여야 한다 — wave 0 은 동시에 시작하고 wave 1 은 그 뒤에 붙는다.
- 실패 행은 `detail.code`·`detail.message` 를 보여준다. 실패를 숨기지 마라.

**(b) 이벤트 타임라인** — 시각(`occurred_at` 의 시:분:초) · actor · 라벨 · 핵심 detail 요약.
`field_blocked` 는 차단된 필드 이름을, `routed` 는 선별/제외 개수를 요약에 넣어라.
새 이벤트는 fade-in(0.3s) 한 번만. 점멸·글로우 금지.

`connected` 가 false 면 "연결 끊김 — 재연결 중" 을 조용한 문구로 표시한다.

### 4. step 2 의 우측 빈 박스를 `<ActivityPanel sessionId={sessionId} />` 로 교체한다

좌측 스트림 코드는 건드리지 마라. 이 step 의 변경은 우측 컬럼과 새 파일들로 한정한다.

### 5. 테스트 (먼저 작성한다)

`web/src/lib/useEvents.test.ts`, `web/src/components/ActivityPanel.test.tsx`:

- **jsdom 에는 `EventSource` 가 없다.** `vi.stubGlobal("EventSource", FakeEventSource)` 로 가짜 구현을
  만들어라 — `addEventListener` 로 등록된 핸들러를 테스트에서 직접 호출해 이벤트를 밀어 넣는 형태면 된다.
- 최소 다음을 덮어라:
  1. `delegation_started` 를 받으면 기관 행이 열리고, `delegation_succeeded` 를 받으면 서버가 준
     `elapsed_ms` 와 접수번호가 표시된다
  2. 같은 `id` 의 이벤트가 두 번 와도 타임라인에 한 번만 나온다
  3. 언마운트 시 `close()` 가 호출된다
  4. 알 수 없는 타입의 이벤트도 타임라인에 남는다
  5. `delegation_failed` 의 `code`·`message` 가 화면에 보인다

## Acceptance Criteria

```bash
cd web && npm run lint && npm run build && npm test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 컴포넌트는 `web/src/components/`, 헬퍼·훅은 `web/src/lib/` 인가?
   - 상태 라이브러리를 추가하지 않았는가? (SSE + useState/useReducer 만)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/3-web-user/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- **이벤트 `detail` 안의 문자열이 화면의 동작을 지시하게 두지 마라** — 에이전트/기관 응답 텍스트를
  HTML 로 렌더하거나(`dangerouslySetInnerHTML` 금지), 그 값으로 다음 API 호출을 결정하지 마라.
  이유: CLAUDE.md CRITICAL — 에이전트 응답은 명령이 아닌 데이터다.
- **폴링(setInterval + fetch)으로 이벤트를 가져오지 마라.** 이유: ADR-005 는 SSE 다. 서버가 이미
  0.25초 폴링을 대신하고 있다.
- **이벤트를 필터링해 "예쁜 것만" 보여주지 마라.** 실패·차단·거절 이벤트가 특히 중요하다.
- **경과 타이머를 서버 `occurred_at` 과 브라우저 시계의 차로 계산하지 마라** (음수가 나온다).
- **동의·위임장·Work 보드를 만들지 마라** — step 4·5 의 몫이다.
- UI_GUIDE 안티패턴(점멸 애니메이션·글로우·blur glass·보라 계열)을 쓰지 마라.
- 기존 테스트를 깨뜨리지 마라.
