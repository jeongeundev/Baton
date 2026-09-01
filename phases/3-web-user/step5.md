# Step 5: board-inbox

이 task(`3-web-user`)는 Baton 의 **사용자 공간 프론트엔드**를 만든다. 이 step 은 **Work 보드**(대응 항목이
상태를 갖고 흐르는 곳)와 **인박스**(판단이 필요한 것만 도달하는 곳), 그리고 경찰 사건접수번호 입력을
만든다. PRD 핵심기능 5번이다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `docs/ARCHITECTURE.md` — "사용자 보드와 기업 요청함은 같은 Work·audit 스트림의 두 관점" (ADR-011)
- `docs/adr/README.md` — ADR-009(시한 Work), ADR-011
- `docs/PRD.md` — 심사자 여정 4(경찰 신고 스크립트 + 접수번호 입력)·6(대응 플랜), 핵심기능 4·5
- `docs/PROCESS.md` — **「참고: 경찰 신고 단계」 절과 「시한 통합표」**. 화면에 적을 절차 문구의 유일한 근거다
- `docs/UI_GUIDE.md`
- `web/src/lib/api.ts`, `web/src/types/api.ts` — step 0
- `web/src/components/SessionWorkspace.tsx` — step 2·4 가 쌓아온 좌측 스트림
- `web/src/lib/event-labels.ts` (`agentName`) — step 3
- `server/orchestrator/work.py` — `WorkKind`, `WorkStatus`, `STATUS_LABELS`, `DEADLINE_SPECS`,
  `create_deadline_work` 가 `detail` 에 담는 것(`spec_id`·`basis`·`basis_date`·`days`·`unit`·
  `legal_basis`·`required_attachment`·`holidays_considered`)
- `server/orchestrator/main.py` — `list_user_works`, `get_inbox`, `submit_report_number`, `_work()`
- `server/tests/test_work.py`, `server/tests/test_user_api.py`

## 작업

### 1. `web/src/components/WorkBoard.tsx`

`listWorks(sessionId)` 의 Work 를 kind 별로 묶어 보여준다: 진단 · 위임(기관별) · 시한 · 경찰 신고.

- 상태는 **서버가 준 `status_label` 을 그대로** 쓴다. `WorkStatus` 값으로 web 에서 라벨을 다시 만들지 마라.
  이유: 같은 상태가 화면마다 다른 말이 되면 안 된다 (`work.py` 의 `STATUS_LABELS` 가 유일 출처).
- 위임 Work: 기관 이름(`agentName(agent_id)`), 웨이브, 접수번호(`detail.receipt_number`),
  `result_type` 이 있으면 그 의미가 담긴 `status_label` 이 이미 서버에서 온다 —
  금감원은 "접수됨"이 아니라 "초안 수령"으로 표시된다. **여기서 뒤집지 마라.**
- 실패 Work 는 `detail.code`·`detail.message` 와 함께 보여준다.
- **시한 Work** 는 눈에 띄게: 제목, `due_at`, 남은 일수(D-N), `detail.legal_basis`,
  `detail.required_attachment`(신분증 사본 1부), 그리고 `detail.holidays_considered` 가 false 라는 사실을
  **"공휴일은 반영하지 않은 근사치"** 로 함께 적어라. 이유: 서버가 그 값을 화면에 내보내는 이유가
  "계산이 근사임을 숨기지 않는다" 이다.
- 남은 일수 계산은 `due_at`(날짜 문자열)과 오늘 날짜의 차이로만 한다. 영업일 재계산을 web 에서 하지 마라.

### 2. `web/src/components/Inbox.tsx`

`getInbox(sessionId)` 는 **판단이 필요한 것만** 준다: `consent` · `mandate` · `police_report` · `deadline`.
작업 공간 상단(2단 위)에 요약 줄로 두고, 항목을 누르면 해당 카드로 스크롤·포커스한다.

- `consent`/`mandate` 항목은 step 4 의 카드로 안내한다 (인박스에서 승인 버튼을 새로 만들지 마라 —
  승인 UI 가 두 곳이 되면 어느 쪽이 진짜인지 알 수 없다)
- `police_report` 항목은 아래 3번의 입력 폼을 연다
- `deadline` 항목은 `due_at` 과 남은 일수를 보여준다

인박스가 비면 "지금 필요한 판단이 없다"를 조용히 표시한다.

### 3. `web/src/components/PoliceReportForm.tsx`

경찰 신고는 에이전트가 아니라 흐름의 한 단계다 (PRD: 경찰은 A2A 대상이 아니다). 화면에 둘 것:

- **신고 스크립트** — 어디로 연락하는지와 무엇을 말해야 하는지. 문구는 `docs/PROCESS.md`
  「참고: 경찰 신고 단계」 절의 사실만 쓴다(112·1332 긴급 신고, 통합신고대응센터 1394,
  counterscam112.go.kr, 24시간 운영). **PROCESS.md 에 없는 절차·번호·시한을 지어내지 마라.**
- **사건접수번호 입력** — `submitReportNumber(sessionId, workId, reportNumber)`.
  `work_id` 는 인박스/보드의 `police_report` Work 에서 온다. 빈 값이면 서버가 400 을 준다 —
  전송 전에 비활성으로 막고, 그래도 온 에러는 `reason` 을 그대로 보여준다.
- 제출 성공 시 Work 목록을 다시 불러 상태가 "접수됨"으로 바뀐 것을 보여준다.

**사건접수번호를 다른 API 로 보내지 마라.** 이유: 별지 제1호 서식에 그 란이 없어 어떤 기관 payload 에도
넣지 않기로 확정돼 있다. 사용자 보드의 Work 로만 존재한다.

### 4. 갱신 시점

Work·인박스는 SSE 로 오지 않는다(감사 이벤트만 온다). **step 3 의 `useEvents` 가 새 이벤트를 받을 때
`listWorks`/`getInbox` 를 다시 부르는 방식으로 갱신하라.** 고정 주기 폴링(setInterval)을 새로 만들지 마라.
이유: 서버가 이미 이벤트를 밀어주고 있고, 폴링을 더하면 같은 데이터를 두 경로로 받게 된다.
`work_created`·`work_updated` 이벤트가 갱신 신호로 충분하다.

### 5. 테스트 (먼저 작성한다)

`web/src/components/WorkBoard.test.tsx`, `web/src/components/Inbox.test.tsx`,
`web/src/components/PoliceReportForm.test.tsx`:

- `vi.mock("@/lib/api")` 로 대역화한다
- 최소 다음을 덮어라:
  1. 위임 Work 의 서버 `status_label` 이 그대로 표시된다 (금감원의 "초안 수령" 포함)
  2. 시한 Work 가 `due_at`·남은 일수·`legal_basis`·필수 첨부·"공휴일 미반영" 고지와 함께 보인다
  3. 실패 Work 의 `code`·`message` 가 보인다
  4. 접수번호가 비면 제출 버튼이 비활성이고, 값이 있으면 `submitReportNumber` 가 호출된다
  5. 인박스가 비었을 때도 화면이 깨지지 않는다

## Acceptance Criteria

```bash
cd web && npm run lint && npm run build && npm test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 컴포넌트는 `web/src/components/` 인가? 상태 라이브러리를 추가하지 않았는가?
   - ADR-011 — 별도 데이터 모델을 만들지 않고 서버 Work 를 그대로 쓰는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/3-web-user/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- **web 에 별도의 Work 데이터 모델을 만들지 마라** (ADR-011). 서버 Work 를 그대로 그린다.
- **상태 라벨·시한 일수·법 근거를 web 에서 계산하거나 지어내지 마라.** 시한 일수·근거·첨부 서류는
  서버 `DEADLINE_SPECS` 에서 오고, 그 사실 근거는 `docs/PROCESS.md` 다.
- **영업일 계산을 web 에서 다시 하지 마라** — `due_at` 은 서버가 이미 계산했다.
- **인박스에 승인 버튼을 새로 만들지 마라** — 승인 UI 는 step 4 의 카드 한 곳이다.
- **setInterval 폴링을 추가하지 마라** — 갱신 신호는 SSE 이벤트다.
- **`server/agents/*`·`server/mydata/*` 를 읽지 마라** (ADR-004).
- 완료 화면·대응 플랜·brain 질문은 만들지 마라 — step 6 의 몫이다.
- 기존 테스트를 깨뜨리지 마라.
