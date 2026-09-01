# Step 3: request-inbox

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙
- `/docs/adr/README.md` — **ADR-011(3역할 루프·접수 확인 환류)**, ADR-004(데이터 이원화), ADR-006(결정론적 안전장치)
- `/docs/PRD.md` — 심사자 여정 7번, 보안 4계층 중 "통신"
- `/docs/UI_GUIDE.md`
- `/server/orchestrator/main.py` — `list_company_requests`, `acknowledge_company_request`, `_delegation_fields`, `_work`
- `/server/orchestrator/minimize.py` — `AGENT_FIELD_SCOPES`, `filter_payload`. 어떤 필드가 어느 기관에 나가는지의 실제 근거
- `/server/orchestrator/dispatch.py` — `DELEGATION_STARTED` 를 기록하는 부분 (`detail.fields` 가 어떻게 만들어지는지)
- `/web/src/lib/api.ts` — step 0 의 `listRequests`, `ackRequest`
- `/web/src/types/api.ts` — `CompanyRequest`
- `/web/src/components/CorpConsole.tsx` — step 1 의 셸
- `/web/src/components/WorkBoard.tsx` — Work 카드 표시의 기존 관례
- `/web/src/lib/detail.ts` — `readString`, `readNumber` (감사 이벤트 detail 을 안전하게 읽는 헬퍼)

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

기업 콘솔의 **요청함 탭**을 만든다. 심사자 여정의 마지막 고리 — 사용자가 위임한 신청이 기관에 도착하고, 기관의 [접수 확인]이 사용자 Work 상태를 갱신해 루프가 닫힌다.

### 1. `web/src/components/RequestInbox.tsx` 생성

**(1) 목록 조회는 셸에 둔다**

`listRequests(sessionId, agentId)` 호출을 `RequestInbox` 안에 두지 말고 **`CorpConsole`(step 1 의 셸)로 끌어올려라.** 셸이 다음을 갖는다:

- `requests: CompanyRequest[]` 상태 — 마운트 시와 `agentId` 변경 시 조회
- `events` 에 이 기관 관련 이벤트(`delegation_started` / `delegation_succeeded` / `delegation_failed` / `work_updated`)가 들어오면 다시 조회
- 재조회 함수 — 접수 확인 성공 직후 하위에서 호출한다

**셸에 두는 이유**: 같은 목록을 step 4 의 현황 탭이 상태 라벨 사전을 만드는 데 쓰고, step 5 의 워크플로우 스트립이 단계 상태를 계산하는 데 쓴다. 세 컴포넌트가 각자 fetch 하면 같은 데이터를 세 번 가져오고, 갱신 시점이 어긋나 화면끼리 다른 말을 하게 된다.

폴링 타이머를 새로 만들지 마라 — SSE 는 step 1 의 `useEvents` 가 이미 붙여 두었다.

```tsx
export default function RequestInbox({
  sessionId,
  agentId,
  requests,
  events,
  onAcknowledged,
}: {
  sessionId: string;
  agentId: string;
  requests: CompanyRequest[];
  events: AuditEvent[];
  onAcknowledged: () => void;   // 셸의 요청 목록 재조회
}): ReactElement
```

목록이 비어 있으면 "아직 도착한 요청이 없다"는 상태를 보여준다. 심사자가 사용자 모드에서 위임을 실행하기 전에는 정상적으로 빈 상태다.

**(2) 요청 카드**

각 `CompanyRequest` 마다 표시한다:

- `title` 과 `status_label` — **서버가 준 라벨을 그대로 쓴다**
- `receipt_number` (있을 때)
- `elapsed_ms` — 처리 경과. 사람이 읽는 단위로 표시하되 값 자체를 가공하지 마라
- `created_at` / `updated_at`
- **받은 항목** — `fields` 배열을 그대로 나열한다. 서버가 실제로 전달한 잎 경로(`victim_name`, `damage_transfer.amount_krw` 같은 점 표기)다

**받은 항목이 이 화면의 핵심이다.** 허브는 값이 아니라 경로만 기록하므로 여기에 표시할 수 있는 것도 경로뿐이다. 경로를 한글로 바꾸는 매핑 테이블을 만들지 마라 — 서버 필드명이 바뀌어도 화면이 조용히 옛 이름을 보여주게 된다. 대신 이 목록이 무엇인지 한 줄로 설명하라(예: "이 요청으로 전달받은 항목"). 기관을 전환하면 목록이 달라지는 것 자체가 최소화의 증거다 (주민등록번호는 명의보호에만 나간다 — `minimize.AGENT_FIELD_SCOPES` 참조).

- **차단된 항목** — `events` 중 `field_blocked` 이면서 `detail.agent_id` 가 현재 `agentId` 인 것이 **있을 때만** 그 `detail.blocked_fields` 를 표시한다. 정상 여정에서는 0건이므로 평소에는 이 영역이 나타나지 않는다. 이벤트가 없는데 "차단 0건" 같은 자리를 만들지 마라

**(3) 접수 확인**

- 버튼을 누르면 `ackRequest(sessionId, agentId, workId)` 를 호출하고, 성공하면 `onAcknowledged()` 로 셸의 목록을 다시 읽는다 (반환된 Work 를 프론트 상태에 직접 밀어 넣지 마라 — 목록의 진실은 서버에 있다)
- **`result_type` 이 `null` 이 아닌 요청에는 접수 확인 버튼을 두지 마라.** `draft_received`(금감원 초안 수령)·`registration`(명의보호 등록 완료)은 이미 종착한 결과이며 접수 확인 절차가 없다. 서버가 이 경우 `status_label` 을 "초안 수령"/"등록 완료"로 준다
- 이미 `confirmed` 상태인 요청에도 버튼을 두지 마라
- 처리 중에는 버튼을 비활성화하고 `web/src/components/Spinner.tsx` 를 쓴다

### 2. `CorpConsole.tsx` 의 요청함 탭에 연결

step 1 이 만든 자리표시자를 `RequestInbox` 로 바꾼다. 기관이 선택되지 않은 상태(등록된 에이전트가 하나도 없을 때)의 표시도 처리하라.

### 3. 테스트 `web/src/components/RequestInbox.test.tsx`

- 도착한 요청의 제목·상태 라벨·접수번호·받은 항목을 표시한다
- [접수 확인]을 누르면 `ackRequest` 가 호출되고 상태가 갱신된다
- `result_type` 이 있는 요청에는 접수 확인 버튼이 없다
- `field_blocked` 이벤트가 없으면 차단 항목 영역이 렌더되지 않는다
- 접수 확인 성공 후 `onAcknowledged` 가 호출된다
- 셸에서 조회한 목록이 `agentId` 변경 시 다시 읽히는지 `CorpConsole.test.tsx` 에서 확인한다

## Acceptance Criteria

```bash
cd web && npm run build && npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 서버 라벨(`status_label`)을 그대로 쓰는가? web 에서 상태 문구를 새로 만들지 않았는가?
   - `agents/`·`mydata/` 의 데이터 파일을 직접 참조하지 않았는가? (ADR-004)
   - SSE 를 새로 만들지 않고 상위에서 받은 `events` 를 썼는가?
   - 요청 목록 조회가 셸 한 곳에만 있는가?
   - UI_GUIDE 안티패턴을 쓰지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/4-web-corp/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `fields` 의 경로를 한글 라벨로 바꾸는 매핑 테이블을 만들지 마라. 이유: 서버의 필드명이 바뀌면 화면이 조용히 어긋난다. 경로 표기가 범위표·차단 기록·전달 기록에서 같은 말을 하도록 설계돼 있다(`minimize.leaves`).
- 전달된 값(피해자 이름·계좌번호 등)을 지어내 표시하지 마라. 이유: 허브는 값을 저장하지 않는다. 화면에 값이 보이면 그것은 위조다.
- `status_label` 을 web 에서 다시 만들거나 `status` 코드로 자체 매핑하지 마라.
- 차단 항목 영역을 이벤트 없이 항상 렌더하지 마라. 이유: 정상 여정에서 차단은 0건이고, 빈 칸은 "차단 기능이 죽었나"라는 오해를 만든다.
- 새 폴링 타이머를 만들지 마라. 이유: SSE 가 이미 붙어 있다.
- 요청 목록을 `RequestInbox` 안에서 다시 fetch 하지 마라. 이유: step 4·5 가 같은 목록을 쓴다.
- `server/` 아래 어떤 파일도 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라
