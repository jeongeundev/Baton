# Step 0: api-client

이 task(`3-web-user`)는 Baton 의 **사용자 공간 프론트엔드**를 만든다. 서버(`server/`)는 이미 완성돼
있고 HTTP 로 모든 기능을 노출한다. 이 step 은 그 서버에 붙는 **데이터 접근 레이어**만 만든다 —
React 컴포넌트는 다음 step 부터다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `docs/ARCHITECTURE.md` — 디렉토리 구조와 데이터 흐름
- `docs/adr/README.md` — 특히 ADR-004(데이터 이원화), ADR-005(감사 로그·SSE), ADR-006(동의·위임장)
- `docs/PRD.md` — 심사자 여정 1~7
- `server/orchestrator/main.py` — **이 step 이 타입으로 옮길 응답의 원천**. 모든 라우트와 응답 조립이 여기 있다
- `server/orchestrator/work.py` — `Work` dataclass, `WorkStatus`, `WorkKind`, `STATUS_LABELS`
- `server/orchestrator/audit.py` — `AuditEvent` dataclass, 이벤트 타입 상수 목록
- `server/orchestrator/diagnosis.py` — `_card()` 가 만드는 진단 카드 구조, `SIGNAL_LABELS`
- `server/orchestrator/profile.py` — `masked_profile()` 이 내보내는 형태
- `server/orchestrator/routing.py` — `RoutingResult`, `_skip()`
- `server/orchestrator/consent.py` / `mandate.py` — `Consent`, `Mandate` dataclass
- `server/orchestrator/claim.py` — `FRAUD_TYPES`
- `server/tests/test_user_api.py`, `server/tests/test_journey.py` — 실제 응답 예시가 담긴 테스트
- `web/package.json`, `web/tsconfig.json`, `web/vitest.config.mts` — 이미 세팅된 프론트 인프라

## 작업

### 1. `web/src/types/api.ts` — 서버 응답 타입

서버 응답을 그대로 옮긴 타입만 선언한다. **각 타입 위에 출처를 한 줄 주석으로 남겨라**
(예: `// server/orchestrator/main.py get_user_session`). 필드를 지어내지 마라 — 서버가 주지 않는
필드를 타입에 넣으면 화면이 없는 데이터를 그리게 된다.

선언할 타입(서버 코드로 필드를 확인해 채워라):

- `MaskedProfile` — `institution_name`, `holder{name, birth_date, address, phone, mobile, email}`,
  `accounts[]{account_num, prod_name}`, `transaction_count`, `period{from_date, to_date}`, `fetched_at`.
  주민등록번호는 서버가 내보내지 않는다 — 타입에도 없어야 한다.
- `StartedSession` — `session_id`, `profile`, `demo_notice`
- `SessionInfo` — `session_id`, `created_at`, `profile`, `llm_calls_remaining`
- `DiagnosisCard` — `suspicious`, `transaction | null`{`occurred_at`, `amount_krw`, `channel`,
  `counterparty_masked`}, `signals[]`{`id`, `label`, `evidence`}, `baseline`{`withdrawal_max_krw`,
  `withdrawal_median_krw`, `reviewed_count`, `period`}, `confidence`, `summary`
- `DiagnosisResponse` — `card`, `work: Work | null`
- `WorkStatus` / `WorkKind` — 서버 `StrEnum` 값과 **문자열 리터럴 유니온**으로 1:1 대응
- `Work` — `id`, `session_id`, `kind`, `title`, `status`, `agent_id`, `due_at`, `detail`,
  `created_at`, `updated_at`, `result_type`, `status_label`.
  `detail` 은 `Record<string, unknown>` 이다 — kind 마다 내용이 다르므로 세부 타입을 만들지 마라.
- `ConsentCard` — `situation`, `selected[]`{`agent_id`, `name`, `skill_id`, `reason`, `depends_on`},
  `skipped[]`{`agent_id`, `skill_id`, `code`, `reason`}, `scope`{`agents`, `grants`, `fields`},
  `fraud_types: Record<string, {label, statement}>`
- `Consent` / `GrantedConsent`(= Consent + `fraud_type`), `IssuedMandate`{`mandate_id`, `issued_at`,
  `expires_at`, `grants`, `revoked_at`}, `Mandate`
- `DispatchStarted` — `started`, `agents`
- `InboxItem` — `type: "consent" | "mandate" | "police_report" | "deadline"`, `title`,
  `work_id?`, `due_at?`
- `AuditEvent` — `id`, `session_id`, `occurred_at`, `actor`, `type`, `work_id`, `detail`
- `BrainResult` — `{ answer, llm_calls_remaining }` / `{ plan, llm_calls_remaining }`
- `Meta` — `demo_notice`, `fraud_types`

### 2. `web/src/lib/api.ts` — fetch 클라이언트

시그니처(내부 구현은 재량):

```ts
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;   // 서버가 준 code. 없으면 "unknown"
  readonly reason: string; // 서버가 준 reason. 없으면 상태 텍스트
}

export function apiBase(): string;              // NEXT_PUBLIC_API_BASE, 없으면 http://localhost:8000
export function eventsUrl(sessionId: string): string;  // SSE URL — step 3 이 쓴다. 쿼리는 붙이지 않는다

export function startSession(): Promise<StartedSession>;
export function getSession(sessionId: string): Promise<SessionInfo>;
export function runDiagnosis(sessionId: string): Promise<DiagnosisResponse>;
export function getDiagnosis(sessionId: string): Promise<DiagnosisResponse>;
export function getConsentCard(sessionId: string): Promise<ConsentCard>;
export function grantConsent(sessionId: string, fraudType: string): Promise<GrantedConsent>;
export function revokeConsent(sessionId: string): Promise<Consent>;
export function issueMandate(sessionId: string): Promise<IssuedMandate>;
export function revokeMandate(sessionId: string): Promise<Mandate>;
export function startDispatch(sessionId: string): Promise<DispatchStarted>;
export function listWorks(sessionId: string): Promise<Work[]>;
export function getInbox(sessionId: string): Promise<InboxItem[]>;
export function submitReportNumber(
  sessionId: string, workId: string, reportNumber: string,
): Promise<Work>;
export function getResponsePlan(sessionId: string): Promise<{ plan: string; llm_calls_remaining: number }>;
export function askBrain(sessionId: string, question: string): Promise<{ answer: string; llm_calls_remaining: number }>;
export function getMeta(): Promise<Meta>;
```

핵심 규칙:

- **에러는 전부 `ApiError` 로 정규화한다.** 서버는 실패 시 `{"code": "...", "reason": "..."}` 를 준다
  (`main.py` 의 `_error()`). 등록 거절만 `{"accepted": false, "reason_code", "reason"}` 형태인데
  그 라우트는 이 task 범위가 아니다. 응답 body 가 JSON 이 아닐 수도 있다 — 파싱 실패해도 던져라.
  이유: 화면이 `error.code` 로 분기해야 "동의가 없다(409 no_consent)"와 "세션이 없다(404 not_found)"를
  다르게 안내할 수 있다.
- `listWorks` / `getInbox` 는 서버의 `{"items": [...]}` 를 벗겨 배열만 돌려준다.
- `getDiagnosis` 는 진단 이력이 없으면 404 `diagnosis_not_found` 로 실패한다 — 삼키지 말고 `ApiError`
  로 던져라. 호출자(step 2)가 그걸 보고 `runDiagnosis` 를 부른다.
- 요청 헤더는 필요한 것만: POST 에 `Content-Type: application/json`. 인증 헤더는 없다 —
  이 데모에 로그인은 없다.
- **`credentials` 옵션을 켜지 마라.** 서버 CORS 는 `allow_origins` 화이트리스트로 열려 있고 쿠키를
  쓰지 않는다.

### 3. 테스트 (먼저 작성한다)

`web/src/lib/api.test.ts`:

- `vi.stubGlobal("fetch", ...)` 로 응답을 흉내 낸다. **MSW 등 새 의존성을 추가하지 마라.**
- 최소 다음을 덮어라:
  1. `startSession()` 이 `POST {base}/sessions` 를 부르고 `session_id` 를 돌려준다
  2. `listWorks()` 가 `{items:[...]}` 를 배열로 벗겨 준다
  3. 서버가 409 `{"code":"no_consent","reason":"착수 동의가 없다"}` 를 주면 `ApiError` 가 던져지고
     `status`·`code`·`reason` 이 채워진다
  4. `grantConsent()` 가 body 에 `{"fraud_type": ...}` 를 실어 보낸다
  5. `eventsUrl()` 이 `{base}/sessions/{id}/events` 를 준다 (쿼리 없음)

## Acceptance Criteria

```bash
cd web && npm run lint && npm run build && npm test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가? (타입은 `web/src/types/`, 헬퍼는 `web/src/lib/`)
   - ADR 기술 스택을 벗어나지 않았는가? (새 런타임 의존성 추가 없음)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/3-web-user/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
     (다음 step 이 쓸 export 이름과 파일 경로를 반드시 요약에 담아라)
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- **`server/agents/*` 나 `server/mydata/*` 의 데이터 파일을 읽거나 그 값을 web 으로 복사하지 마라.**
  이유: ADR-004 데이터 이원화. 화면에 나오는 모든 금융 데이터는 HTTP 응답에서만 와야 한다.
  타입을 확인하려고 `server/orchestrator/*.py` 를 읽는 것은 괜찮다.
- **React 컴포넌트나 훅을 만들지 마라.** 이유: 이 step 은 데이터 접근 레이어다. 컴포넌트는 step 1~6 의
  몫이고, 지금 만들면 다음 step 이 덮어쓰며 충돌한다.
- **SSE(EventSource) 로직을 여기 넣지 마라.** 이유: step 3 이 훅으로 만든다. 여기서는 `eventsUrl()`
  하나만 노출한다.
- **응답을 프론트에서 재가공하지 마라** — 마스킹된 값을 다시 자르거나, 상태 라벨을 새로 만들거나,
  금액 포맷을 바꿔 저장하지 마라. 이유: 서버가 유일한 사실 출처다. 표시용 포맷은 컴포넌트에서 한다.
- 기존 테스트를 깨뜨리지 마라 (`web/src/app/page.test.tsx` 는 step 1 에서 대체된다 — 지금은 그대로 둔다).
