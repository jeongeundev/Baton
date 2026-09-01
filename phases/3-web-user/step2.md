# Step 2: session-shell

이 task(`3-web-user`)는 Baton 의 **사용자 공간 프론트엔드**를 만든다. 이 step 은 세션 작업 공간의
2단 골격(좌 대응 스트림 / 우 활동 패널)과 그 첫 카드인 **진단 카드**까지 만든다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `docs/UI_GUIDE.md` — 색상·컴포넌트·레이아웃 규칙과 안티패턴
- `docs/PRD.md` — 심사자 여정 2번(진단 카드 문구), `docs/ARCHITECTURE.md`, `docs/adr/README.md`
- `web/src/types/api.ts`, `web/src/lib/api.ts` — step 0 의 API 클라이언트
- `web/src/lib/session-storage.ts`, `web/src/components/DemoNoticeBanner.tsx`,
  `web/src/app/page.tsx` — step 1 산출물
- `server/orchestrator/diagnosis.py` — 진단 카드의 `signals`·`baseline`·`confidence`·`summary` 가
  각각 무엇인지. `SIGNAL_LABELS` 는 서버가 라벨까지 실어 보낸다
- `server/orchestrator/profile.py` 의 `masked_profile`
- `server/tests/test_user_api.py` — 진단 라우트의 실제 응답 예시

## 작업

### 1. `web/src/app/session/[id]/page.tsx`

Next 15 App Router 에서 **`params` 는 Promise 다.** 서버 컴포넌트에서 `const { id } = await params;` 로
풀고, 실제 화면은 `"use client"` 컴포넌트에 `sessionId` 로 넘겨라. 이유: 클라이언트 컴포넌트에서
`params` 를 직접 쓰면 Next 15 에서 타입·런타임 에러가 난다.

### 2. `web/src/components/SessionWorkspace.tsx` (client)

작업 공간의 뼈대. 아래 배치를 지킨다 (UI_GUIDE: 2단, `max-w-6xl`, 좌측 정렬):

```
[데모 고지 배너 — layout 에서 이미 상시 노출]
[세션 헤더: 기관명 · 마스킹 프로필 요약 · LLM 잔여 호출 · 기업 콘솔 링크]
[인박스 자리]                      <- step 5 가 채운다. 지금은 렌더하지 않는다
┌ 좌: 대응 스트림 ──────┐ ┌ 우: 활동 패널 ─────┐
│ 진단 카드             │ │ (빈 골격)          │
│ (동의·위임장·완료는   │ │  step 3 이 채운다  │
│  step 4·6 이 채운다)  │ │                    │
└───────────────────────┘ └────────────────────┘
```

부트스트랩 순서:
1. `getSession(sessionId)` — 404 `not_found` 면 `clearSessionId()` 후 랜딩(`/`)으로 보낸다.
   이유: 서버 재기동으로 DB 가 비면 죽은 세션 ID 가 localStorage 에 남는다.
2. 성공하면 `saveSessionId(sessionId)` — URL 로 직접 들어온 심사자도 이 세션을 이어가게 한다
3. `getDiagnosis(sessionId)` 를 부르고, 404 `diagnosis_not_found` 면 `runDiagnosis(sessionId)` 를 부른다.
   **`runDiagnosis` 는 서버에서 멱등이다**(기존 진단 Work 를 재사용한다) — 그래도 매 렌더마다 부르지
   않도록 `useEffect` 의 의존성을 `sessionId` 로 고정하고 중복 실행을 막아라.
4. 로딩 중에는 스켈레톤이 아니라 짧은 상태 문구를 보여준다 (UI_GUIDE: 스피너 1종)

우측 컬럼은 이 step 에서 **빈 박스 + "활동 기록이 여기에 표시된다" 안내**만 둔다. step 3 이
`<ActivityPanel sessionId={...} />` 로 교체한다.

### 3. `web/src/components/ProfileSummary.tsx`

`MaskedProfile` 을 그대로 표시한다: 기관명, 계좌주(마스킹된 이름·연도·시/구·연락처), 계좌 목록
(마스킹 계좌번호 + 상품명), 조회 기간, 거래 건수.

**받은 문자열을 다시 가공하지 마라** — 추가 마스킹도, 마스킹 해제도 하지 마라. 이유: 마스킹 규칙은
서버 `profile.py` 한 곳에만 있어야 한다. 화면에서 한 번 더 자르면 규칙이 두 곳으로 갈라진다.

"허브가 보관하는 것은 이 요약뿐이고 거래 상세는 각 기관에 남는다"는 한 줄을 덧붙여라 (ADR-004).

### 4. `web/src/components/DiagnosisCard.tsx`

`DiagnosisCard` 타입을 받아 표시한다:

- `summary` 를 카드 제목으로 (서버가 이미 `⚠ 이상거래 의심: 오늘 14:02 498만원 이체 — 평소 패턴과 다름`
  형태로 만든다). **문구를 프론트에서 다시 조립하지 마라.**
- `transaction` — 발생 시각, 금액, 채널, 마스킹된 상대. 금액은 화면 표시용으로만 `toLocaleString("ko-KR")`
  포맷을 쓴다
- `signals[]` — 서버가 준 `label` 을 그대로 나열한다. **`SIGNAL_LABELS` 를 web 에 복사하지 마라.**
- `baseline` — "평소 최대 출금 / 중앙값 / 검토한 출금 건수 / 조회 기간"을 근거로 함께 보여준다.
  이유: 진단이 왜 나왔는지 보이지 않으면 이 화면은 그냥 경고 문구다
- `confidence` (`high`/`medium`/`low`) 는 배지로. 긴급 상태에만 시맨틱 레드를 쓴다
- `suspicious: false` 인 경우도 렌더할 수 있어야 한다 — "이상거래 없음" 카드

진단 Work 가 있으면 `status_label` 을 그대로 배지로 보여준다. **상태 라벨을 web 에서 새로 만들지 마라**
(서버 `work.STATUS_LABELS` 가 유일 출처다).

### 5. 테스트 (먼저 작성한다)

`web/src/components/DiagnosisCard.test.tsx`, `web/src/components/SessionWorkspace.test.tsx`:

- `vi.mock("@/lib/api")` 로 `getSession`/`getDiagnosis`/`runDiagnosis` 를 대역화한다
- 최소 다음을 덮어라:
  1. 진단 카드가 `summary`·금액·신호 라벨·`baseline` 근거를 보여준다
  2. `getDiagnosis` 가 404 `diagnosis_not_found` 로 실패하면 `runDiagnosis` 가 한 번 호출된다
  3. `getSession` 이 404 `not_found` 면 `clearSessionId()` 가 불리고 `/` 로 push 된다
  4. `suspicious: false` 카드도 깨지지 않고 렌더된다

## Acceptance Criteria

```bash
cd web && npm run lint && npm run build && npm test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 컴포넌트는 `web/src/components/`, 타입은 `web/src/types/` 인가?
   - 상태 라이브러리를 추가하지 않았는가? (useState/useReducer + fetch 만 — ARCHITECTURE "상태 관리")
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/3-web-user/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
     (다음 step 이 붙을 자리 — 좌측 스트림·우측 패널의 컴포넌트 이름과 props — 를 요약에 담아라)
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- **SSE(EventSource)를 붙이지 마라.** 이유: step 3 이 훅으로 만든다. 지금 붙이면 두 곳에서 연결이 열린다.
- **동의 카드·위임장·Work 보드·인박스를 만들지 마라.** 이유: step 4·5 의 몫이다.
- **서버 라벨·문구를 web 에 복사하지 마라** (`STATUS_LABELS`, `SIGNAL_LABELS`, 진단 `summary` 조립).
  이유: 같은 상태가 화면마다 다른 말이 된다.
- **`server/agents/*`·`server/mydata/*` 의 데이터를 읽거나 값을 web 에 복사하지 마라** (ADR-004).
- **마스킹된 값을 풀거나 더 자르지 마라.**
- UI_GUIDE 안티패턴(blur glass·그라데이션 텍스트·글로우·보라 계열·중앙 정렬)을 쓰지 마라.
- 기존 테스트를 깨뜨리지 마라.
