# Step 2: agent-registry

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙
- `/docs/adr/README.md` — **ADR-013(등록은 화이트리스트 + Agent Card 검증)**, ADR-008(이기종 에이전트), ADR-001(A2A)
- `/docs/PRD.md` — 심사자 여정 1번, 보안 4계층 중 "등록"
- `/docs/UI_GUIDE.md` — 색상·입력 필드·버튼 규칙
- `/server/orchestrator/registry.py` — 검증 순서와 거부 사유 코드. `ALLOWED_AGENT_PATHS`, `allowed_hosts`, `register_agent` 의 `reject(...)` 호출들을 전부 읽어라
- `/server/orchestrator/main.py` — `register_company_agent`, `list_company_agents`, `_agent`
- `/web/src/lib/api.ts` — step 0 의 `listAgents`, `registerAgent`
- `/web/src/types/api.ts` — `RegisteredAgent`, `RegistrationResult`
- `/web/src/components/CorpConsole.tsx` — step 1 의 셸. 이 컴포넌트가 붙을 자리와 받을 props
- `/web/src/lib/event-labels.ts` — `eventLabel`, `actorLabel`, `agentName`
- `/web/src/components/ConsentCard.tsx` — 목록·사유 표시 컴포넌트의 기존 관례

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

기업 콘솔의 **에이전트 등록 탭**을 만든다.

### 1. `web/src/components/AgentRegistry.tsx` 생성

```tsx
export default function AgentRegistry({
  sessionId,
  agents,
  events,
  onRegistered,
}: {
  sessionId: string;
  agents: RegisteredAgent[];
  events: AuditEvent[];
  onRegistered: () => void;   // CorpConsole 의 목록 재조회 (step 1 의 refresh 함수)
}): ReactElement
```

props 이름은 step 1 의 `CorpConsole` 이 실제로 넘기는 것에 맞춰라. 세 부분으로 구성한다.

**(1) 등록된 에이전트 목록**

각 항목에 표시할 것: `name`, `institution`, 에이전트 ID(`id`), 스킬(`skills` 의 `name`), 등록 시각(`registered_at`), 그리고 **범위 배지**.

범위 배지는 `scope` 필드로 만든다 — `"global"` 이면 "기본 등록", `"session"` 이면 "이 세션에서 등록". 심사자가 직접 등록한 것이 구별되어야 ADR-008 의 "등록의 효과"가 보인다.

**(2) 등록 폼**

- `card_url` 입력 필드 하나와 등록 버튼
- 입력 예시를 화면에 안내한다: `${apiBase()}/agents/credit-guard` — `apiBase()` 는 `web/src/lib/api.ts` 에서 가져온다. 문자열을 직접 조립하지 마라(배포 시 서버 주소가 달라진다)
- 제출 → `registerAgent(sessionId, cardUrl)`
  - `accepted: true` → 입력을 비우고 `onRegistered()` 호출, 성공 메시지에 등록된 에이전트 이름 표시
  - `accepted: false` → **`reason_code` 와 `reason` 을 그대로 화면에 표시한다.** 서버 문구를 web 에서 다시 쓰지 마라
  - `ApiError` → `error.reason` 표시

**(3) 최근 등록 시도 이력**

`events` 중 `agent_registered` 와 `agent_registration_rejected` 두 종류만 골라 시간순으로 짧게 보여준다. 거부 이벤트는 `detail.reason_code` 와 `detail.reason` 을, 성공 이벤트는 `detail.name`(또는 `detail.agent_id`)을 표시한다. 실제로 서버 `registry.py` 가 그 detail 에 싣는 키만 읽어라 — 없는 키를 추측하면 키가 바뀌어도 조용히 통과한다.

**이 이력이 필요한 이유**: 심사자가 잘못된 URL 을 넣어 거부당한 사실은 요청함에도 현황 숫자에도 남지 않고 감사 로그에만 남는다. 이것이 "검증이 실제로 돌았다"는 유일한 화면 증거이며 ADR-013 의 증명이다.

### 2. `CorpConsole.tsx` 의 등록 탭에 연결

step 1 이 만든 자리표시자를 `AgentRegistry` 로 바꾼다. 셸의 다른 부분(세션 확보·선택기·SSE)은 건드리지 마라.

### 3. 테스트 `web/src/components/AgentRegistry.test.tsx`

- 등록된 에이전트 목록과 범위 배지("기본 등록"/"이 세션에서 등록")를 표시한다
- 등록 성공 시 `onRegistered` 가 호출된다
- 등록 거부(`accepted: false`) 시 `reason_code` 와 `reason` 이 화면에 보이고 `onRegistered` 는 호출되지 않는다
- `agent_registration_rejected` 이벤트가 이력에 사유와 함께 나타난다

## Acceptance Criteria

```bash
cd web && npm run build && npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 컴포넌트 위치는 `web/src/components/` 인가?
   - UI_GUIDE 의 입력 필드·버튼 규칙을 따르는가? 안티패턴을 쓰지 않았는가?
   - 서버가 준 문구(`reason`, `institution`, `name`)를 web 에서 다시 만들지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/4-web-corp/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 프론트에서 host·path 화이트리스트를 흉내 내 잘못된 URL 을 미리 막지 마라. 이유: 검증과 거부 기록은 서버가 수행하며, 심사자가 미인증 URL 을 넣어본 사실이 감사 로그에 남아야 검증이 실제로 돌았다는 것이 증명된다 (ADR-013). 프론트가 먼저 막으면 서버 검증이 한 번도 실행되지 않는다.
- 거부 사유 문구를 web 에서 새로 쓰거나 `reason_code` 를 한글로 번역하는 매핑 테이블을 만들지 마라. 이유: 서버가 이미 한국어 사유를 준다.
- 등록 성공 후 목록을 프론트 상태에 직접 밀어 넣지 마라. `onRegistered()` 로 서버에서 다시 읽어라. 이유: 서버가 부여한 `scope`·`registered_at`·`skills` 가 진실이다.
- `server/` 아래 어떤 파일도 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라
