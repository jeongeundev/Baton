# Step 4: corp-stats

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙
- `/docs/PRD.md` — 핵심 기능 6("기업 콘솔 … 현황 숫자(흡수한 긴급 업무 건수)"), 사용자 정의의 기업(기관) 항목
- `/docs/adr/README.md` — ADR-011
- `/docs/UI_GUIDE.md` — 특히 "숫자 강조 (text-lg font-semibold tabular-nums)"
- `/server/orchestrator/main.py` — `get_company_stats`, `list_company_requests`, `_work`
- `/web/src/lib/api.ts` — step 0 의 `getStats`, `listRequests`
- `/web/src/types/api.ts` — `CompanyStats`, `CompanyRequest`
- `/web/src/components/CorpConsole.tsx` — step 1 의 셸
- `/web/src/components/RequestInbox.tsx` — step 3. 같은 데이터를 다른 관점으로 본다

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

기업 콘솔의 **현황 탭**을 만든다. 기관이 이 허브를 통해 흡수한 긴급 업무를 숫자로 보여주는 화면이다 — 기획서와 발표에서 기업 측 가치를 보여주는 장면이다.

### 1. `web/src/components/CorpStats.tsx` 생성

```tsx
export default function CorpStats({
  sessionId,
  agentId,
  requests,
  events,
}: {
  sessionId: string;
  agentId: string;
  requests: CompanyRequest[];   // step 3 에서 CorpConsole(셸)이 들고 있는 목록
  events: AuditEvent[];
}): ReactElement
```

**(1) 조회**

- `getStats(sessionId, agentId)` 로 `total` 과 `by_status` 를 얻는다. 이 호출만 이 컴포넌트가 직접 한다
- `events` 에 이 기관 관련 이벤트(`delegation_*` / `work_updated`)가 들어오면 다시 조회한다 — 접수 확인 직후 숫자가 갱신되어야 루프가 닫히는 것이 보인다
- **요청 목록은 직접 조회하지 마라.** step 3 에서 셸(`CorpConsole`)이 이미 들고 있으므로 `requests` props 로 받는다

**(2) 표시**

- `total` 을 주 지표로 크게 — "이 허브를 통해 접수한 요청" 성격의 설명을 붙인다. UI_GUIDE 의 숫자 강조 스타일(`tabular-nums`)을 쓴다
- `by_status` 를 상태별로 분해해 표시한다

**상태 라벨 규칙 (중요)**: `by_status` 의 키는 `filed` · `confirmed` 같은 **상태 코드**이고 서버는 여기에 라벨을 붙여 주지 않는다. web 에서 상태 코드 → 한글 매핑 테이블을 새로 만들지 마라. 대신 props 로 받은 `requests` 에서 `status` → `status_label` 사전을 만들어 쓴다. 사전에 없는 상태 코드가 나오면 코드를 그대로 표시한다.

이유: 라벨의 유일한 출처는 서버(`work.STATUS_LABELS` 와 `_work` 의 `result_type` 처리)다. web 이 사본을 들면 서버가 바뀌어도 화면이 조용히 옛 라벨을 보여준다.

**(3) 빈 상태**

아직 도착한 요청이 없으면 `total` 은 0 이다. "아직 접수한 요청이 없다"를 자연스럽게 표시하되, 0 을 숨기지 마라.

### 2. `CorpConsole.tsx` 의 현황 탭에 연결

step 1 이 만든 자리표시자를 `CorpStats` 로 바꾼다. 기관이 선택되지 않은 상태도 처리하라.

### 3. 테스트 `web/src/components/CorpStats.test.tsx`

- `total` 과 상태별 건수를 표시한다
- 상태 라벨을 props 의 `requests` 에 있는 `status_label` 에서 가져온다 (사전에 없는 코드는 코드 그대로)
- 관련 이벤트가 들어오면 다시 조회한다
- `total` 이 0 이면 빈 상태를 표시한다

## Acceptance Criteria

```bash
cd web && npm run build && npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 상태 라벨을 web 에서 새로 만들지 않았는가?
   - SSE 를 새로 만들지 않고 상위에서 받은 `events` 를 썼는가?
   - UI_GUIDE 의 숫자 강조 스타일을 따랐는가? 안티패턴을 쓰지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/4-web-corp/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 상태 코드 → 한글 라벨 매핑 테이블을 web 에 만들지 마라. 이유: 라벨의 출처는 서버 하나여야 한다.
- 절감 시간·비용 같은 계산된 지표를 지어내지 마라. 이유: 서버가 주는 것은 건수와 상태뿐이고, 근거 없는 숫자는 심사에서 가장 먼저 무너진다.
- 요청 목록을 이 컴포넌트에서 다시 fetch 하지 마라. 이유: 셸이 이미 들고 있고, 갱신 시점이 어긋나면 현황 숫자와 요청함이 다른 말을 한다.
- 차트 라이브러리를 추가하지 마라. 이유: 표시할 값이 몇 개뿐이고 의존성 추가는 순수 비용이다.
- `server/` 아래 어떤 파일도 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라
