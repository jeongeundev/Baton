# Step 1: consent-flow

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/UI_GUIDE.md`
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/adr/006-deterministic-consent-mandate.md`
- `web/src/fixtures/consent-card.json`, `consent-card-before-registration.json`,
  `granted-consent.json`, `issued-mandate.json`, `dispatch-started.json`, `diagnosis.json`
  — **step 0 이 서버에서 직접 캡처한 실제 응답이다. 계약의 사실은 여기 있다.**
- `web/src/types/api.ts` — 지금 web 이 믿고 있는 계약. 아래 표의 항목이 실제와 다르다.
- `web/src/components/ConsentCard.tsx`, `MandateCard.tsx`, `SessionWorkspace.tsx`
- `server/orchestrator/consent.py` 의 `build_consent_scope` — scope 를 만드는 곳
- `server/orchestrator/workflows/fraud_emergency.py` 의 `WORKFLOW` — step 의 `reason`·`role` 원문
- `server/orchestrator/discovery.py` — `Resolved`/`Pending`/`Skipped` 의 정의

## 배경

서버는 "에이전트를 선별한다"에서 "capability 를 수행할 인증 기관을 발견한다"로 바뀌었다.
그래서 동의 범위의 단위가 **기관**이 아니라 **workflow step** 이다. 지금 web 은 옛 계약을 믿고 있어
`ConsentCard.tsx:75` 의 `card.selected.map` 이 `undefined.map` 으로 죽고,
`SessionWorkspace.tsx:177` 이 없는 `scope.grants` 를 `MandateCard` 에 넘겨 거기서 또 죽는다.

## 작업

### 1. `web/src/types/api.ts` — 아래 항목만 실제 응답에 맞춘다

| 지금 | 실제 (`web/src/fixtures/` 확인) |
|---|---|
| `ConsentCard.situation: string`, `selected: [...]` | `workflow_id`, `title`, `steps: ConsentStep[]` |
| `ConsentCard.skipped: {agent_id, skill_id, code, reason}[]` | `{step_id, capability, code, reason}[]` |
| `ConsentScope { agents, grants, fields }` | `{ workflow_id, steps: ConsentStep[] }` |
| `IssuedMandate.grants: Record<string, string[]>` | `Record<string, string>` — **step_id → capability** |
| `Mandate.scope.grants: Record<string, string[]>` | `Record<string, string>` |
| `DispatchStarted.agents: string[]` | `steps: string[]` |
| `DiagnosisCard` | `workflow_id: string \| null` 필드가 늘었다 |

`ConsentStep` 은 `{ step_id, capability, capability_name, binding: "resolved" | "pending",
agent_id: string \| null, agent_name: string \| null, role: string \| null, reason, fields: string[] }` 다.
정확한 형태는 픽스처를 보고 확정하라.

`Work`·`InboxItem`·`WorkStatus` 는 **이 step 에서 건드리지 마라** — step 2 의 범위다.

### 2. `ConsentCard.tsx` — 기존 카드 골격을 유지하고 정보 위계만 재정렬한다

화면을 새로 디자인하지 마라. 지금의 "선별된 기관 / 제외된 기관과 사유 / 사기 유형 / 동의 버튼"
구조를 그대로 두고, 첫 섹션의 내용만 step 단위로 바꾼다. 각 step 항목은 사용자가 읽는 순서대로
이 세 가지가 먼저 오게 한다:

1. **무슨 업무인가** — `capability_name` (예: "사기계좌 지급정지 요청")
2. **누가 수행하는가** — `binding` 이 `resolved` 면 `agent_name`, `pending` 이면 `role` 과
   "실행 중 인증 기관 자동 확정" 같은 한 줄 설명
3. **어떤 정보를 넘기는가** — `fields` 를 지금과 같은 모노스페이스 칩으로

`capability`·`step_id`·`binding` 값 자체와 `reason` 원문(법 조항이 붙은 긴 문장)은 보조 텍스트나
펼쳐보기(`<details>`)로 내린다.

`pending` step 은 아래처럼 세 칸이 이어지는 형태로 읽혀야 한다. 기관명이 코드에 박혀 있는 것이
아니라 capability 와 실행 결과로 발견된다는 사실이 여기서 드러나는 것이 이 step 의 목적이다.

```
사기계좌 지급정지 요청  →  은행A가 확인한 수취은행  →  실행 중 인증 기관 자동 확정
```

`skipped` 항목은 `reason` 을 본문으로 쓰고 `capability` 는 보조 텍스트로 둔다. 서버 `Skipped` 에는
`agent_id` 가 없으므로 `agentName(item.agent_id)` 를 쓸 수 없다.

### 3. `MandateCard.tsx` — grants 가 `{step_id: capability}` 다

`Object.entries(grants).map(([agentId, actions]) => actions.map(...))` 는 문자열에 `.map` 을 부르므로
죽는다. 위임 범위는 "어느 기관에게"가 아니라 **"어느 업무를"** 허용하는 것으로 바뀌었다.
`SessionWorkspace` 가 넘겨주는 동의 카드의 `steps` 와 `step_id` 로 맞춰 사람이 읽을 문장을 만든다.

파일 상단의 `ACTION_LABELS` 사전을 제거하라. 서버가 `capability_name` 을 주므로 web 이 같은 라벨을
두 번 정의할 이유가 없다 — `server/orchestrator/work.py` 의 `STATUS_LABELS` 주석이 같은 원칙을 적어뒀다.

### 4. `SessionWorkspace.tsx` — 배선

`grants={loaded.consentCard.scope.grants}` (177행) 는 존재하지 않는 키다. `MandateCard` 가 위임 범위를
문장으로 만들 수 있도록 동의 카드의 `steps` 를 넘기는 형태로 바꾼다.

### 5. 테스트

`ConsentCard.test.tsx`·`MandateCard.test.tsx` 의 손으로 쓴 픽스처를 `web/src/fixtures/*.json` import 로
교체한다. `SessionWorkspace.test.tsx` 는 **컴파일과 통과가 되는 최소한만** 손보라 — 전 여정 통합
테스트로 다시 쓰는 것은 step 4 의 범위다.

픽스처를 타입으로 검증하려 들지 마라. JSON import 는 문자열 리터럴을 넓은 `string` 으로 추론해서
`"resolved" | "pending"` 같은 union 에 그대로 할당되지 않는다. 테스트에서 컴포넌트에 넘길 때
`as` 로 좁혀라. 타입 ↔ 응답 정합은 `server/tests/test_web_contract.py` 가, 타입 ↔ 화면 정합은
렌더 테스트가 지킨다.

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
   - `consent-card.json` 을 넣으면 step 4개가 모두 그려지고 `undefined` 문자열이 화면에 없다
   - `suspend` step 에 픽스처의 `role` 문자열(`은행A가 확인한 수취은행`)이 그대로 나오고, 그 옆에
     실행 중 확정된다는 설명이 함께 보인다
   - `consent-card-before-registration.json` 을 넣으면 제외 사유가 그려진다
   - `issued-mandate.json` 의 `grants` 로 위임 범위 문장이 만들어지고 크래시하지 않는다
3. 아키텍처 체크리스트:
   - UI_GUIDE 의 색·간격 규칙을 벗어나지 않았는가?
   - 서버가 이미 주는 라벨(`capability_name`·`agent_name`)을 web 에서 다시 정의하지 않았는가?
   - 새 의존성을 추가하지 않았는가?
4. 결과에 따라 `phases/7-web-contract/index.json` 의 step 1 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `server/**` 를 수정하지 마라. 이유: 계약의 사실은 step 0 이 캡처한 픽스처이고, 서버를 web 에
  맞춰 바꾸기 시작하면 task 6 의 검증된 동작이 무너진다. 서버가 틀렸다고 판단되면 고치지 말고
  summary 에 적어라.
- `web/src/fixtures/*.json` 을 손으로 고치지 마라. 이유: 실제 응답과 달라지는 순간 이 픽스처는
  옛 픽스처와 똑같은 함정이 된다. 갱신이 필요하면 `BATON_WRITE_WEB_FIXTURES=1` 로 재생성하라.
- `types/api.ts` 의 `Work`·`InboxItem`·`WorkStatus` 를 건드리지 마라. 이유: step 2 가 그 축을
  담당하고, 두 step 이 같은 타입을 동시에 고치면 어느 쪽 변경이 화면을 살렸는지 알 수 없다.
- 동의 카드를 새로 디자인하지 마라. 이유: 요청은 정보 위계 재정렬이지 화면 개편이 아니다.
- 승인 횟수를 늘리지 마라. 이유: PRD 가 사용자 승인을 2회로 압축했다.
- 기존 테스트를 깨뜨리지 마라.
