# Step 1: corp-shell

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙
- `/docs/ARCHITECTURE.md` · `/docs/adr/README.md` (ADR-008 등록의 효과, ADR-011 3역할 루프, ADR-012 데모 고지)
- `/docs/PRD.md` — "심사자 여정" 1·7번
- `/docs/UI_GUIDE.md` — 색상·컴포넌트·안티패턴. 화면을 만들기 전에 반드시 읽어라
- `/web/src/app/corp/page.tsx` — 이 step 이 대체할 자리표시자
- `/web/src/app/page.tsx` — 랜딩. 마지막 섹션의 역할 전환 안내 문구를 손본다
- `/web/src/components/SessionWorkspace.tsx` — 사용자 화면의 셸 구성 관례 (좌/우 배치, 로딩·에러 처리)
- `/web/src/lib/session-storage.ts` — `loadSessionId` / `clearSessionId` (localStorage 키 `baton.session_id`)
- `/web/src/lib/useEvents.ts` — SSE 구독 훅. 기업 콘솔도 이것을 그대로 쓴다
- `/web/src/lib/api.ts` — step 0 에서 추가된 `listAgents` 등
- `/web/src/types/api.ts` — step 0 에서 추가된 `RegisteredAgent`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

기업 콘솔의 셸을 만든다. **탭 내용은 다음 step 들이 채운다. 이 step 은 껍데기와 공통 상태까지다.**

### 1. `web/src/components/CorpConsole.tsx` 생성

```tsx
export default function CorpConsole(): ReactElement
```

`"use client"` 컴포넌트다. 책임은 네 가지다.

**(1) 세션 확보**

기업 API 는 전부 `/sessions/{session_id}/...` 이므로 세션 ID 가 있어야 한다. `loadSessionId()` 로 읽는다.

- 세션 ID 가 없으면 → 콘솔 대신 안내 카드를 보여준다: 데모 세션을 먼저 시작해야 한다는 설명과 `/` 로 가는 링크. **여기서 `startSession()` 을 부르지 마라.**
- 세션 ID 가 있으면 → `getSession(sessionId)` 으로 유효성을 확인한다. `ApiError` 의 status 가 404 면 `clearSessionId()` 후 같은 안내 카드를 보여준다 (서버가 재시작돼 옛 세션이 사라진 경우).

**세션을 여기서 만들지 않는 이유**: `POST /sessions` 는 마이데이터 수신까지 한 번에 수행한다. 기업 콘솔이 세션을 만들면 심사자가 마이데이터 전송요구 동의 화면(랜딩의 동의 카드)을 영영 보지 못한 채 프로필이 수신된다. 동의 화면은 PRD 핵심 기능 1 이다.

**(2) 기관 선택기**

`listAgents(sessionId)` 결과가 기관 목록의 **유일한 출처**다. 선택된 기관의 `agent_id` 를 컴포넌트 상태로 들고, 하위 탭에 넘긴다.

- 초기 선택은 목록의 첫 항목
- 목록이 비어 있으면 선택 없이 등록 탭만 쓸 수 있는 상태로 둔다
- 각 항목은 이름(`name`)으로 표시한다. 서버가 주는 값을 쓰고, `bank-a` → `은행A` 같은 매핑 테이블을 새로 만들지 마라 — `web/src/lib/event-labels.ts` 의 `agentName` 이 이미 있으니 필요하면 그것만 쓴다
- 목록을 다시 불러오는 함수(예: `refreshAgents`)를 만들어 하위(등록 탭)에 넘긴다. 등록 성공 직후 선택기에 새 기관이 나타나야 한다

**하드코딩 금지 이유**: credit-guard 는 초기 미등록이고 심사자가 직접 등록한다. 등록 전에는 목록에 없다가 등록 후 나타나는 것이 ADR-008 의 "등록의 효과가 눈에 보인다"는 증명이다. 4개 기관을 코드에 박으면 이 증명이 사라진다.

**(3) 탭 프레임**

탭 3개: `에이전트 등록` · `요청함` · `현황`. 선택 상태는 `useState` 로 관리한다 (라우팅 분리 금지 — URL 은 `/corp` 하나다).

이 step 에서는 각 탭 자리에 "다음 단계에서 연결됩니다" 수준의 자리표시자를 둔다. step 2·3·4 가 각각 등록·요청함·현황을 채운다.

탭 전환을 프로그램적으로 할 수 있도록 선택 상태를 바꾸는 함수를 컴포넌트 안에 두어라 — step 5 의 워크플로우 스트립이 단계를 눌렀을 때 해당 탭으로 이동시킨다.

**(4) SSE 구독**

`useEvents(sessionId)` 를 호출해 `events` 와 `connected` 를 얻고, 하위 탭에 넘길 수 있게 준비한다. 기업 콘솔이 새로 SSE 를 만들지 말고 이 훅을 그대로 쓴다 — 사용자 보드와 기업 요청함은 같은 audit 스트림의 두 관점이다 (ADR-011).

### 2. `web/src/app/corp/page.tsx` 대체

자리표시자를 `CorpConsole` 렌더링으로 바꾼다. 페이지 파일에는 로직을 두지 마라 (`web/src/app/session/[id]/page.tsx` 와 같은 관례).

### 3. 헤더

`max-w-6xl` 안에 제목("기업 콘솔"), 기관 선택기, 그리고 우측에 사용자 모드로 돌아가는 링크(`/session/{sessionId}`)를 둔다. 데모 고지 배너는 `web/src/app/layout.tsx` 의 `DemoNoticeBanner` 가 이미 모든 화면에 깔고 있으므로 **여기서 다시 만들지 마라**.

### 4. `web/src/app/page.tsx` 안내 문구 수정

현재 랜딩 마지막 섹션은 "먼저 기업 모드에서 명의보호 에이전트를 등록하면…" 이라고 안내하는데, 기업 콘솔은 세션이 있어야 동작하므로 이 순서대로 하면 심사자가 안내 카드에 막힌다. 문구를 **세션 시작 후 기업 모드로 가는 동선**으로 고쳐라. `/corp` 링크 자체는 유지한다.

이 파일에서 문구·링크 외의 것은 건드리지 마라.

### 5. 테스트 `web/src/components/CorpConsole.test.tsx`

`web/src/components/Inbox.test.tsx` 의 관례를 따른다 (`vi.mock("@/lib/api")`, 한글 테스트명, Testing Library).

- 세션 ID 가 없으면 안내와 랜딩 링크를 보여주고 `startSession` 을 부르지 않는다
- 세션 ID 가 있으면 `listAgents` 결과로 기관 선택기를 채운다
- `getSession` 이 404 `ApiError` 면 안내 카드로 떨어진다
- 탭을 누르면 선택된 탭이 바뀐다

## Acceptance Criteria

```bash
cd web && npm run build && npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 컴포넌트는 `web/src/components/`, 페이지는 `web/src/app/` 인가?
   - UI_GUIDE 의 색상·컴포넌트 규칙을 따르는가? 안티패턴(backdrop-blur, 그라데이션 텍스트, 보라 계열, 글로우)을 쓰지 않았는가?
   - 상태 라이브러리를 추가하지 않고 `useState` 만 썼는가? (ARCHITECTURE.md 상태 관리)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/4-web-corp/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"` (CorpConsole 이 하위에 넘기는 props 이름과 탭 전환 함수 이름을 요약에 남겨라 — step 2·3·4·5 가 그 자리에 붙는다)
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `server/` 아래 어떤 파일도 수정하지 마라. 이유: 기업 API 계약은 task 2 에서 확정됐다.
- 기업 콘솔에서 `startSession()` 을 부르지 마라. 이유: 마이데이터 전송요구 동의 화면을 건너뛰게 된다.
- 기관 목록을 코드에 하드코딩하지 마라. 이유: 등록 전/후 목록이 달라지는 것이 ADR-008 의 증명이다.
- `/corp/registry` 같은 하위 라우트를 만들지 마라. 이유: 탭 상태만으로 충분하고, 라우트 간 세션·기관 선택 상태를 옮기는 코드가 순수 비용이다.
- 데모 고지 배너를 새로 만들지 마라. 이유: layout 에 이미 있고, 두 번 표시된다.
- 사용자 화면(`SessionWorkspace.tsx` 등)을 수정하지 마라. 이미 "기업 콘솔 →" 링크가 있다.
- 기존 테스트를 깨뜨리지 마라
