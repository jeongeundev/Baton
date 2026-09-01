# Step 0: corp-api-client

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙
- `/docs/ARCHITECTURE.md` — 디렉토리 구조와 데이터 흐름
- `/docs/adr/README.md` — 특히 ADR-011(3역할 루프), ADR-013(등록 검증)
- `/server/orchestrator/main.py` — 기업 API 라우트 5종. `register_company_agent`, `list_company_agents`, `list_company_requests`, `acknowledge_company_request`, `get_company_stats` 와 헬퍼 `_agent`, `_work`, `_error` 를 반드시 읽어라
- `/server/orchestrator/registry.py` — `RegisteredAgent`, `RegistrationResult`, `_skills`
- `/web/src/lib/api.ts` — 기존 사용자 API 클라이언트 (여기에 이어 쓴다)
- `/web/src/types/api.ts` — 기존 타입 정의 (여기에 이어 쓴다)
- `/web/src/lib/api.test.ts` — 기존 테스트 관례 (여기에 이어 쓴다)

기존 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

기업 콘솔(task 4)이 쓸 API 클라이언트를 추가한다. **이 step 은 타입과 함수만 만든다. 화면은 만들지 않는다.**

### 1. `web/src/types/api.ts` 에 타입 추가

기존 파일의 관례를 그대로 따른다 — 각 타입 위에 출처 서버 코드 경로를 주석으로 적는다.

```ts
// server/orchestrator/main.py _agent
export interface RegisteredAgent {
  id: string;
  name: string;
  card_url: string;
  rpc_url: string;
  skills: Array<{ id: string; name: string; description: string; tags: string[] }>;
  institution: string | null;
  registered_at: string;
  registered_by: string;
  owner_session_id: string | null;
  scope: "global" | "session";
}

// server/orchestrator/main.py register_company_agent
export type RegistrationResult =
  | { accepted: true; agent: RegisteredAgent }
  | { accepted: false; reason_code: string; reason: string };

// server/orchestrator/main.py list_company_requests
export interface CompanyRequest {
  work_id: string;
  title: string;
  status: WorkStatus;
  status_label: string;
  result_type: string | null;
  created_at: string;
  updated_at: string;
  elapsed_ms: number | null;
  receipt_number: string | null;
  fields: string[];
}

// server/orchestrator/main.py get_company_stats
export interface CompanyStats {
  agent_id: string;
  total: number;
  by_status: Record<string, number>;
}
```

`skills` 의 형태는 `server/orchestrator/registry.py` 의 `_skills` 가 실제로 무엇을 담는지 확인하고 맞춰라.

### 2. `web/src/lib/api.ts` 에 함수 추가

기존 `request` / `post` / `sessionPath` 헬퍼를 그대로 재사용한다.

```ts
export function listAgents(sessionId: string): Promise<RegisteredAgent[]>          // GET  /sessions/{sid}/registry — { items } 를 벗겨서 배열로 반환
export function registerAgent(sessionId: string, cardUrl: string): Promise<RegistrationResult>  // POST /sessions/{sid}/registry
export function listRequests(sessionId: string, agentId: string): Promise<CompanyRequest[]>     // GET  /sessions/{sid}/requests/{agentId} — { items } 를 벗긴다
export function ackRequest(sessionId: string, agentId: string, workId: string): Promise<Work>   // POST /sessions/{sid}/requests/{agentId}/{workId}/ack
export function getStats(sessionId: string, agentId: string): Promise<CompanyStats>             // GET  /sessions/{sid}/stats/{agentId}
```

**핵심 규칙 — `registerAgent` 의 422 처리**

서버는 등록 거부를 **HTTP 422 + `{ "accepted": false, "reason_code": "...", "reason": "..." }`** 로 돌려준다. 이 응답에는 다른 API 의 에러 형식(`{ code, reason }`)에 있는 `code` 키가 **없다**. 기존 `request()` 헬퍼는 `response.ok` 가 false 면 무조건 `ApiError` 를 던지므로 그대로 쓰면 거부 사유 코드가 유실된다.

따라서 `registerAgent` 만은 `request()` 를 거치지 말고 `fetch` 를 직접 호출해, **201 과 422 를 모두 정상 반환값으로** 처리하라:

- 201 → `{ accepted: true, agent }`
- 422 → `{ accepted: false, reason_code, reason }` (본문 그대로)
- 그 외 상태(404 세션 없음 등) → 기존과 동일하게 `ApiError` 를 던진다

이유: 미인증 URL 이 거부되고 그 사유가 화면에 표시되는 것이 ADR-013 의 증명이다. 거부를 예외로 삼켜 "등록 실패" 한 마디로 뭉개면 증명이 사라진다.

`agentId` 와 `workId` 는 URL 경로에 들어가므로 기존 `sessionPath` 와 같이 `encodeURIComponent` 로 감싼다.

### 3. `web/src/lib/api.test.ts` 에 테스트 추가

기존 파일의 관례를 따른다 — `vi.stubGlobal("fetch", ...)` 로 응답을 만들고, 호출된 URL·메서드까지 검증한다. 최소한 아래를 덮어라:

- `listAgents` 가 `{ items }` 봉투를 벗겨 배열을 돌려준다
- `registerAgent` 가 **201 에서 `accepted: true`** 를 돌려준다
- `registerAgent` 가 **422 에서 예외를 던지지 않고 `accepted: false` 와 `reason_code` 를 돌려준다**
- `ackRequest` 가 `POST /sessions/{sid}/requests/{agentId}/{workId}/ack` 를 부른다

## Acceptance Criteria

```bash
cd web && npm run build && npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가? (타입은 `web/src/types/`, fetch 헬퍼는 `web/src/lib/`)
   - ADR 기술 스택을 벗어나지 않았는가? (상태 라이브러리·HTTP 라이브러리 추가 금지)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/4-web-corp/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"` (추가한 타입명과 함수명, 422 처리 규칙을 반드시 요약에 남겨라 — 다음 step 이 이 계약 위에서 시작한다)
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `server/` 아래 어떤 파일도 수정하지 마라. 이유: 기업 API 는 task 2 step 7 에서 계약이 확정됐고, task 4 는 그 계약을 소비하기만 한다.
- 새 npm 의존성을 추가하지 마라. 이유: 배포 대상이 Vercel 이고 기존 스택(Next.js 15 + fetch)으로 충분하다.
- 화면 컴포넌트를 만들지 마라. 이유: 이 step 의 범위는 클라이언트 계층 하나다.
- 서버가 이미 계산해 주는 값(`status_label`, `scope`, `reason`)을 web 에서 다시 만들지 마라. 이유: 라벨이 두 곳에 존재하면 서버가 바뀌어도 화면이 조용히 옛 값을 표시한다.
- 기존 테스트를 깨뜨리지 마라
