# Step 1: landing-onboarding

이 task(`3-web-user`)는 Baton 의 **사용자 공간 프론트엔드**를 만든다. 이 step 은 앱 셸(데모 고지 배너)과
랜딩 화면 — 개념 설명, 마이데이터 연동 동의, 세션 시작 — 을 만든다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `docs/PRD.md` — 특히 "심사자 여정" 1~2 와 핵심기능 8번(셀프 데모 온보딩), MVP 제외 사항의 고지 문구
- `docs/UI_GUIDE.md` — **AI 슬롭 안티패턴 표를 반드시 지켜라**
- `docs/ARCHITECTURE.md`, `docs/adr/README.md` (ADR-004·ADR-010·ADR-012)
- `web/src/types/api.ts`, `web/src/lib/api.ts` — step 0 이 만든 API 클라이언트
- `web/src/app/layout.tsx`, `web/src/app/page.tsx`, `web/src/app/globals.css` — 현재 스캐폴딩
- `server/orchestrator/main.py` 의 `start_user_session` 과 `server/orchestrator/session.py` —
  세션 시작이 실제로 무엇을 하는지(마이데이터 수신까지 한 번에 끝난다)
- `server/orchestrator/profile.py` 의 `fetch_profile`/`masked_profile` — 무엇을 받아 무엇을 보관하는지

## 작업

### 1. `web/src/components/DemoNoticeBanner.tsx`

`"데모 서비스 — 실제 피해 시 112·1332"` 를 상시 노출하는 배너. `layout.tsx` 의 `<body>` 최상단에 넣어
**모든 화면에 항상 보이게** 한다 (ADR-012). 문구는 서버 `DEMO_NOTICE` 와 동일해야 한다.
닫기 버튼을 두지 마라.

### 2. `web/src/lib/session-storage.ts`

```ts
export function saveSessionId(sessionId: string): void;
export function loadSessionId(): string | null;
export function clearSessionId(): void;
```

`localStorage` 키는 `"baton.session_id"` 하나다. **SSR 안전하게 작성하라** — `typeof window === "undefined"`
일 때 `loadSessionId()` 는 `null` 을 주고 저장은 무시한다. 이유: Next 15 App Router 는 이 코드를 서버에서도
평가한다.

기업 콘솔(task 4)이 같은 키를 읽어 같은 세션의 요청함을 본다. 키 이름을 바꾸지 마라.

### 3. `web/src/app/page.tsx` — 랜딩

한 화면에 세 덩어리를 세로로 둔다. 좌측 정렬, `max-w-6xl`.

**(a) 개념 설명 (30초)** — PRD 의 문제 정의와 차별점을 3~4줄로. "안내가 아니라 절차의 병렬 실행"이
핵심이다. 수치(피해액·환급률 22.4%)는 PRD 문구를 쓰되 지어내지 마라.

**(b) 마이데이터 연동 동의 화면** — 실제 마이데이터가 동의 후 인가코드를 발급하는 순서를 화면으로 재현한다.
적을 것:
- 제공 기관(모의) 과 전송 요구 항목: 계좌 목록 · 최근 거래내역 · 계좌주 정보
- 이용 목적: 이상거래 진단과 피해구제 신청서 조립
- 보유·파기: 요약만 **암호화 저장**, 상세 거래는 허브가 보관하지 않는다 (ADR-004)
- 화면 표시는 마스킹된 값만 사용한다는 사실
- **동의 체크박스 없이는 시작 버튼이 활성화되지 않는다**

여기에 **구체적인 계좌번호·이름·금액 같은 값을 적지 마라.** 이유: 연동 전이라 허브는 아직 아무 값도
받지 않았다. 화면에 값이 있으면 그것은 지어낸 데이터다.

**(c) 시작 버튼** — `[동의하고 테스트 계정으로 시작]`:
1. `startSession()` 호출
2. 성공 시 `saveSessionId(session_id)` 후 `router.push(`/session/${session_id}`)`
3. 실패 시 `ApiError.reason` 을 그대로 보여주고 다시 시도할 수 있게 둔다 (버튼 잠금 해제)
4. 호출 중에는 버튼을 비활성화하고 진행 표시를 보여준다 — 중복 클릭으로 세션이 두 개 생기면 안 된다

**(d) 역할 전환 안내** — 심사자가 두 역할을 오간다는 것을 알려주는 짧은 안내와 `/corp` 링크.
PRD 여정 1번이 "기업 모드에서 명의보호 에이전트 등록"으로 시작한다는 사실을 적어라.

이미 세션이 있으면(=`loadSessionId()` 가 값을 주면) 랜딩 상단에 `[진행 중인 세션 이어보기]` 와
`[새로 시작]`(= `clearSessionId()` 후 새 세션) 을 함께 보여준다. 자동 리다이렉트는 하지 마라 —
심사자가 개념 설명을 읽을 기회를 뺏는다.

### 4. `web/src/app/corp/page.tsx` — 자리표시자

"기업 콘솔은 다음 단계에서 연결된다"는 한 화면. **task 4 가 이 파일을 대체한다** — 공들이지 마라.
랜딩 링크가 404 로 끊기지 않게 하는 것이 목적이다.

### 5. 테스트 (먼저 작성한다)

`web/src/app/page.test.tsx` (기존 파일을 대체한다):

- `vi.mock("@/lib/api")` 로 `startSession` 을 대역화하고, `next/navigation` 의 `useRouter` 도 대역화한다
- 최소 다음을 덮어라:
  1. 동의 체크 전에는 시작 버튼이 비활성이다
  2. 동의 후 클릭하면 `startSession()` 이 호출되고 `/session/{id}` 로 push 된다
  3. `startSession()` 이 `ApiError` 로 실패하면 `reason` 이 화면에 보이고 버튼이 다시 눌린다
  4. 데모 고지 문구가 화면에 있다 (배너 컴포넌트 단위 테스트로 대신해도 된다)

## Acceptance Criteria

```bash
cd web && npm run lint && npm run build && npm test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가? (컴포넌트는 `web/src/components/`)
   - ADR 기술 스택을 벗어나지 않았는가? (상태 라이브러리·UI 라이브러리 추가 금지)
   - CLAUDE.md CRITICAL 규칙 — 데모 고지 배너가 상시 노출되는가?
3. 결과에 따라 `phases/3-web-user/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- **UI_GUIDE 의 안티패턴을 쓰지 마라**: `backdrop-filter: blur()`, 그라데이션 텍스트,
  "Powered by AI" 배지, 글로우 애니메이션, 보라/인디고 브랜드색, 배경 gradient orb.
  이유: 심사에서 AI 템플릿으로 읽히는 순간 "도구"라는 인상이 사라진다.
- **랜딩을 마케팅 랜딩페이지로 만들지 마라** — 히어로 섹션, 큰 중앙 정렬 문구, 기능 3열 카드 금지.
  이유: UI_GUIDE 원칙 1 "도구처럼 보여야 한다", 정렬은 좌측 기본이다.
- **동의 화면에 구체적 금융 값을 지어 적지 마라.** 이유: 연동 전에는 허브가 가진 값이 없다.
- **세션 시작 외에 다른 API 를 부르지 마라** — 진단·동의 카드는 step 2·4 의 몫이다.
- **`/session/[id]` 페이지를 만들지 마라.** 이유: step 2 가 만든다. 여기서 만들면 덮어쓰며 충돌한다.
- 기존 테스트를 깨뜨리지 마라.
