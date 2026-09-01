# Step 2: input-required

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/UI_GUIDE.md`
- `/docs/PROCESS.md`
- `/docs/adr/015-agent-delegation-network.md`
- `web/src/fixtures/works-awaiting-input.json`, `inbox-input-required.json`,
  `works-completed.json`, `inbox-completed.json`, `inbox-consent.json`, `inbox-mandate.json`
  — **step 0 이 서버에서 직접 캡처한 실제 응답이다. 계약의 사실은 여기 있다.**
- `web/src/types/api.ts` (step 1 에서 동의·위임장 축은 이미 고쳐졌다)
- `web/src/lib/api.ts`, `web/src/components/Inbox.tsx`, `WorkBoard.tsx`,
  `SessionWorkspace.tsx`, `PoliceReportForm.tsx`
- `server/orchestrator/work.py` — `WorkStatus.AWAITING_INPUT`, `STATUS_LABELS`, 전이 허용 표
- `server/orchestrator/main.py` 의 `get_inbox` 와 `resume_work`
- `server/orchestrator/dispatch.py` 의 `INPUT_REQUESTED`·`INPUT_REJECTED` 기록 지점과 `decline_input`
- `server/agents/credit_guard/agent.py` — 정책의 `optional: ["address"]`

## 배경

명의보호 기관은 차단 등록 결과와 해제 절차를 **등기로 통지**해야 한다. 이동전화 회선이 도용됐을 수
있어 문자로만 통지할 수 없기 때문이다. 그래서 이 기관만 A2A Task 를 `INPUT_REQUIRED` 로 멈추고
주소를 추가로 요구한다. 허브는 그 주소를 이미 마이데이터로 갖고 있으므로 **사용자는 아무것도
입력하지 않고 1클릭으로 승인**하면 되고, 그 승인이 `CONSENT_EXTENDED` 로 기록된 뒤 **같은 A2A
task 가 재개**된다. 요구된 필드가 그 기관 정책의 `optional` 밖이면 허브가 결정론적으로 거절한다
(`INPUT_REJECTED`).

이 서사가 서버에는 전부 있고 화면에는 전혀 없다. `types/api.ts` 에 `awaiting_input` 상태가 없고,
`InboxItem` 에 `input_required` 항목이 없으며, `POST /works/{id}/resume` 를 부르는 API 클라이언트도 없다.

## 작업

### 1. `web/src/types/api.ts`

- `WorkStatus` 에 `"awaiting_input"` 을 추가한다.
- `Work` 에 `workflow_id: string | null` 을 추가한다.
- `InboxItem` 을 **판별 union** 으로 바꾼다. 지금은 선택 필드가 붙은 단일 인터페이스라 어떤 항목에
  어떤 키가 있는지 타입이 말해주지 않는다. `inbox-*.json` 네 개를 모두 보고 `consent`·`mandate`·
  `input_required`·`police_report`·`deadline` 각각의 실제 키로 나눠라. `input_required` 항목에는
  `work_id`·`agent_id`·`agent_name`·`step_id`·`needs: { fields: string[]; purpose: string }` 가 있다.

### 2. `web/src/lib/api.ts`

```ts
export function resumeWork(sessionId: string, workId: string, approve: boolean): Promise<...>
```

`POST /sessions/{id}/works/{workId}/resume` 에 `{ approve }` 를 보낸다. 응답이 두 가지라는 점에
주의하라 — `approve: true` 면 202 `{ started: true, work_id }`, `approve: false` 면 200 으로 갱신된
`Work` 가 온다. 두 경우를 호출부가 구분할 수 있는 반환 타입으로 만들어라.

### 3. `web/src/components/InputRequestCard.tsx` (신규)

`PoliceReportForm.tsx` 와 같은 자리·같은 패턴으로 만든다. 인박스 칩은 좁아서 버튼과 요구 필드를
넣으면 레이아웃이 무너지고, 기존에 이미 "인박스에서 클릭하면 해당 카드가 열린다"는 패턴이 있다.

카드에 담을 것:

- 어느 기관이 무엇을 왜 요구하는지 — `agent_name`, `needs.purpose`, `needs.fields`
- **허브가 이미 가진 정보라 입력이 필요 없다는 사실.** 이것이 이 화면의 핵심이다.
- 승인 / 거부 버튼. 승인은 `resumeWork(..., true)`, 거부는 `resumeWork(..., false)`.

거부도 정상 경로다. 거부하면 그 Work 만 실패로 닫히고 나머지 여정은 그대로 끝난다.

### 4. `web/src/components/Inbox.tsx`

`input_required` 항목을 렌더하고, 클릭하면 `InputRequestCard` 가 열리도록 `SessionWorkspace` 에
콜백을 올린다. 지금 `onOpenPoliceReport` 가 하는 것과 같은 구조다.

### 5. `web/src/components/WorkBoard.tsx`

`awaiting_input` Work 가 다른 상태와 구분되어 보이게 한다. 상태 문구는 서버가 `status_label` 로
주므로(`"추가 확인 대기"`) web 에서 새로 만들지 마라.

### 6. `web/src/components/SessionWorkspace.tsx`

`openInputWorkId` 상태와 `InputRequestCard` 배선을 `openPoliceWorkId` 와 대칭으로 추가한다.
승인·거부 후에는 기존 `refresh` 를 부른다. 재개는 비동기로 진행되고 완료는 SSE 의
`work_updated` 가 알려주므로, 화면이 폴링을 새로 만들지 마라.

## Acceptance Criteria

```bash
npm --prefix web run build
npm run lint
npm run test
.venv/bin/python -m pytest server/tests/test_web_contract.py -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 렌더 테스트에서 아래가 확인되는지 본다. 없으면 테스트를 추가하라:
   - `inbox-input-required.json` 을 넣으면 인박스에 그 항목이 뜨고, 클릭하면 카드가 열린다
   - 카드에 `needs.fields`(주소)와 `needs.purpose` 가 보이고 **입력 필드가 없다**
   - 승인 버튼이 `resumeWork(sessionId, workId, true)` 를 부른다
   - 거부 버튼이 `resumeWork(sessionId, workId, false)` 를 부른다
   - `works-awaiting-input.json` 을 넣으면 보드에 `추가 확인 대기` 가 보인다
3. 아키텍처 체크리스트:
   - 상태 라벨을 web 에서 새로 정의하지 않았는가? (서버 `status_label` 사용)
   - 승인·거부 판단을 화면이 추론하지 않고 서버 인박스가 정하는가? (ADR-006)
   - 새 의존성을 추가하지 않았는가?
4. 결과에 따라 `phases/7-web-contract/index.json` 의 step 2 를 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 사용자가 값을 입력하는 폼을 만들지 마라. 이유: 요구되는 `address` 는 허브가 마이데이터로 이미
  가진 값이고, 입력을 받으면 "이미 가진 정보의 추가 사용에 동의한다"는 이 화면의 논지가 사라진다.
- 정책의 `optional` 범위 검사를 web 에서 하지 마라. 이유: 안전장치는 결정론적 서버 코드로만
  강제한다. web 이 같은 판단을 흉내내면 두 곳의 규칙이 갈라진다.
- `server/**` 와 `web/src/fixtures/*.json` 을 수정하지 마라. 이유: step 0 의 픽스처가 계약의 사실이고,
  서버는 이 서사를 이미 테스트로 증명해뒀다.
- `event-labels.ts`·`ActivityPanel.tsx` 를 건드리지 마라. 이유: step 3 의 범위다.
- 재개 완료를 확인하려고 새 폴링을 만들지 마라. 이유: SSE `work_updated` 가 이미 그 신호다.
- 기존 테스트를 깨뜨리지 마라.
