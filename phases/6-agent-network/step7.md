# Step 7: input-required

이 step 이 "A2A 는 단발 RPC 가 아니라 Task lifecycle 이다"를 증명한다.
명의보호가 정상 플로우에서 반드시 한 번 `INPUT_REQUIRED` 를 내고,
사용자 추가 동의 후 **같은 `task_id` 로 재개**되어 완료된다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — 비협상 규칙 (동의·최소화는 결정론적 코드로 강제하고 테스트로 증명한다)
- `/docs/AGENT_NETWORK_DESIGN.md` — **§2 흐름 ⑤의 credit-guard 분기와 ⑥ 사용자 승인, §6「INPUT_REQUIRED 를 내는 에이전트」**
- `/docs/adr/015-agent-delegation-network.md` — `AUTH_REQUIRED` 를 쓰지 않는 이유
- `/docs/adr/006-deterministic-consent-mandate.md`
- `/docs/PROCESS.md` — D 영역(명의도용 차단: 금감원 개인정보 노출자 사고예방시스템 + KAIT M-Safer)
- `/server/agents/credit_guard/agent.py` — 규칙 기반 에이전트, `REQUIRED_FIELDS`, 응답 구조, 마스킹 헬퍼
- `/server/agents/common/executor.py` — `NeedsInput`, `handle(skill_id, payload, prior)`
- `/server/orchestrator/a2a_client.py` — `open_task`·`resume_task`·`AgentReply.needs`
- `/server/orchestrator/work.py` — `WorkStatus`·`ALLOWED_TRANSITIONS`·`STATUS_LABELS`
- `/server/orchestrator/session.py` — `acquire_execution`·`finish_execution`·`execution_state`
- `/server/orchestrator/dispatch.py` — 이전 step 에서 만든 `advance()`
- `/server/orchestrator/consent.py`, `main.py`, `audit.py`, `db.py`(`delegations`)

## 확정된 시나리오 (재설계하지 마라)

명의보호는 `register_identity_theft_block` 요청을 받으면 **주소(`address`)가 없는 한**
`INPUT_REQUIRED` 를 낸다.

> **업무 근거**: 차단 등록 결과와 해제 절차를 등기로 통지해야 한다.
> 이동전화 회선이 이미 도용됐을 수 있어 문자로만 통지할 수 없다.

허브는 마이데이터로 주소를 **이미 갖고 있지만**, 최초 동의 카드의 명의보호 범위(`requires` =
이름·주민등록번호·휴대전화·전화)에 주소가 없어 보내지 않았다. 그래서 사용자는 **입력하지 않고
1클릭으로 "주소를 명의보호에 추가 제공"만 승인**한다. 이것이 `CONSENT_EXTENDED` 다.

`address` 는 `credit-guard` 정책의 `optional` 에 이미 선언돼 있고(step 1),
`register_identity_theft_block` 의 `fields_vocab` 에 있으며(step 0),
`build_block_payload` 가 payload 에 이미 채워 넣는다(step 4). 최소화 필터가 동의 범위 밖이라
잘라내고 있을 뿐이다.

## 작업

### 1) `server/agents/credit_guard/agent.py`

```python
NOTIFICATION_PURPOSE = (
    "차단 등록 결과와 해제 절차를 등기로 통지한다 — 이동전화 회선이 이미 도용됐을 수 있어 "
    "문자로만 통지할 수 없다"
)

async def handle(self, skill_id: str, payload: dict, prior: dict | None = None) -> dict | NeedsInput:
    merged = {**(prior or {}), **payload}
    if not merged.get("address"):
        return NeedsInput(fields=("address",), purpose=NOTIFICATION_PURPOSE)
    return self._register_identity_theft_block(merged)
```

- **`prior` 와 새 `payload` 의 병합은 여기서 한다.** 새 값이 이긴다.
- 기존 `_validate()` 는 그대로 두되 `address` 를 필수 4종에 넣지 마라 —
  `REQUIRED_FIELDS`(pd.fss.or.kr 수집 항목 4종)는 사실 근거가 있는 목록이다.
  주소는 그와 별개의 **통지 수단** 요건이다.
- 응답에 통지 정보를 추가한다:
  `"notification": {"method": "등기우편", "address_masked": <마스킹된 주소>, "reason": NOTIFICATION_PURPOSE}`.
  주소 마스킹 헬퍼를 새로 만들어라(예: 시·군·구까지 남기고 이하 `***`).
  **원문 주소를 응답에 그대로 싣지 마라** — 이 에이전트의 다른 응답 필드가 전부 마스킹돼 있다.

### 2) `server/orchestrator/work.py`

- `WorkStatus.AWAITING_INPUT = "awaiting_input"` 추가, `STATUS_LABELS` 에 `"추가 확인 대기"`.
- `ALLOWED_TRANSITIONS` 갱신:
  - `IN_PROGRESS` → `{AWAITING_APPROVAL, AWAITING_INPUT, FILED, FAILED}`
  - `AWAITING_INPUT` → `{IN_PROGRESS, FILED, FAILED}`
- `AWAITING_INPUT` 을 어떤 kind 의 시작 상태로도 두지 마라.

### 3) `server/orchestrator/session.py`

- 실행 상태에 `waiting_input` 을 추가한다.
- `acquire_execution(session_id)` 가 `idle` **과 `waiting_input`** 에서 `running` 으로 전이하도록 한다
  (재개 후 `advance()` 를 다시 돌리려면 재진입이 필요하다).
- `pause_execution(session_id)` 를 추가한다: `running` → `waiting_input`.
- `finish_execution` 은 `completed`·`failed` 만 받는 지금 동작을 유지한다.

### 4) `server/orchestrator/consent.py`

```python
def extend_consent(*, session_id: str, step_id: str, fields: list[str]) -> Consent: ...
```

- 활성 동의의 scope 에서 그 `step_id` 항목의 `fields` 에 `fields` 를 합집합으로 더한다.
- **새 동의 행을 만들지 마라.** 세션당 활성 동의는 하나라는 규칙(파일 상단 docstring)을 유지한다.
  기존 행의 `scope` 를 갱신한다.
- `audit.CONSENT_EXTENDED` 를 `actor="user"` 로 남긴다:
  `{"consent_id", "step_id", "agent_id", "added_fields": sorted(fields), "purpose"}`.
- scope 에 없는 `step_id` 면 `ConsentError("step_out_of_scope", ...)`.

### 5) `server/orchestrator/dispatch.py`

#### (a) `advance()` 의 `INPUT_REQUIRED` 분기

응답이 `status == "input_required"` 일 때:

1. **정책 대조**: `needs["fields"] ⊆ agent.policy.optional(step.capability)` 인가?
   - **아니면 거부한다.** Work `FAILED`, `audit.INPUT_REJECTED`
     `{"step_id", "agent_id", "requested": [...], "allowed": [...],
       "reason": "정책의 optional 에 없는 필드를 요구했다"}`.
     **그 필드는 보내지 않는다.** 이것이 "기관이 선언한 범위 밖은 요구할 수 없다"의 강제 지점이다.
2. 통과하면:
   - `delegations` 행에 `state="awaiting_input"`, `a2a_task_id`, `a2a_context_id`, `needs`(JSON) 저장
   - Work `IN_PROGRESS` → `AWAITING_INPUT`, `detail_patch` 에 `needs`
   - `audit.INPUT_REQUESTED` `{"step_id", "agent_id", "a2a_task_id", "fields", "purpose"}`
3. 루프가 끝났을 때 `awaiting_input` 인 위임이 하나라도 있으면
   `AdvanceOutcome.finished = False` 이고 호출자가 `session.pause_execution()` 을 부른다.

`AWAITING_INPUT` 인 step 에 의존하는 step 은 실행 가능해지지 않는다(의존 조건은 `completed` 다).

#### (b) `resume()` 신규

```python
async def resume(
    *, session_id: str, work_id: str, workflow: WorkflowDef, mandate_id: str,
    http_client: httpx.AsyncClient,
) -> AdvanceOutcome: ...
```

1. `work_id` 로 `delegations` 행을 찾는다. `state != "awaiting_input"` 이면 `ValueError`.
2. `consent.extend_consent(session_id=..., step_id=..., fields=needs["fields"])` → `CONSENT_EXTENDED`
3. 추가 payload 를 만든다:
   `minimize.filter_payload(step.payload(ctx), requires=frozenset(needs["fields"]),
   consent_fields=extended_consent_fields, ...)`
   — **세 겹 교집합이다**: `needs.fields` ∩ `policy.optional` ∩ 확장된 동의.
   `policy.optional` 대조는 (a) 1 에서 이미 했으므로 `requires` 자리에
   `frozenset(needs["fields"]) & agent.policy.optional(cap)` 을 넘겨라.
4. `mandate.verify_mandate(...)` 를 **다시** 통과해야 한다 — 재개도 위임이다. 만료됐으면 실패다.
5. `a2a_client.resume_task(agent=..., task_id=..., context_id=..., skill_id=cap, payload=추가분)`
   → `audit.TASK_RESUMED` `{"step_id", "agent_id", "a2a_task_id", "fields"}`
6. 완료면 Work `AWAITING_INPUT` → `FILED`, `delegations.state="completed"`, `DELEGATION_SUCCEEDED`.
   실패면 `FAILED`.
7. 이어서 **`advance()` 를 다시 부른다** — 이 step 이 열리면서 실행 가능해진 다음 step 이 있을 수 있다.

거부(`approve=false`)는 `resume()` 이 아니라 별도 경로다: Work `AWAITING_INPUT` → `FAILED`,
`detail_patch={"code": "input_declined", "message": "사용자가 추가 제공을 거부했다"}`,
`DELEGATION_FAILED`. 동의를 확장하지 않고 에이전트에도 아무것도 보내지 않는다.

### 6) `server/orchestrator/main.py`

```python
POST /sessions/{session_id}/works/{work_id}/resume   body: {"approve": bool}
```

- `approve=true` → `dispatch.resume(...)` 를 백그라운드 태스크로. `202`.
- `approve=false` → 위 거부 경로. `200`.
- 활성 위임장이 없으면 `MandateError("not_found", ...)`.
- 대상 Work 가 `AWAITING_INPUT` 이 아니면 `409 invalid_work_state`.
- `GET /sessions/{id}/inbox` 에 항목 추가:
  ```python
  {"type": "input_required", "work_id": ..., "title": ...,
   "agent_id": ..., "agent_name": ..., "step_id": ...,
   "needs": {"fields": [...], "purpose": "..."}}
  ```
  기존 인박스 항목(`consent`·`mandate`·`police_report`·`deadline`)의 형태는 바꾸지 마라.
- `/dispatch` 의 백그라운드 러너가 `AdvanceOutcome.finished` 를 보고
  `session.finish_execution("completed")` 또는 `session.pause_execution()` 을 부르게 한다.

### 7) `server/orchestrator/audit.py`

추가: `INPUT_REQUESTED`, `INPUT_REJECTED`, `CONSENT_EXTENDED`, `TASK_RESUMED`.

## 테스트

**`server/tests/test_credit_guard.py` (확장)**
- 주소 없는 요청 → `NeedsInput(fields=("address",))`, `purpose` 가 통지 근거를 말한다
- `prior` 에 4종 필드, `payload` 에 `address` → 정상 등록 + `notification.method == "등기우편"`
- 응답에 **원문 주소가 없다**(마스킹됨)
- 주소가 있어도 `REQUIRED_FIELDS` 4종이 빠지면 기존대로 `SkillPayloadError`

**`server/tests/test_dispatch.py` (확장)**
- credit-guard 위임 → Work `AWAITING_INPUT`, `delegations.state == "awaiting_input"`,
  `a2a_task_id` 저장, `INPUT_REQUESTED` 감사
- **`awaiting_input` 이 있으면 `AdvanceOutcome.finished is False`**
- **정책 밖 필드 요구 반증**: `optional` 에 없는 필드(`"resident_registration_number"` 등)를
  요구하는 테스트 에이전트를 만들면 → `INPUT_REJECTED`, Work `FAILED`,
  **그 필드가 나가지 않았다**(`delegations.sent_fields` 와 감사로 확인)
- `resume()` → `CONSENT_EXTENDED` + `TASK_RESUMED` + Work `FILED`,
  전송된 추가 필드가 `["address"]` 하나뿐이다
- 만료된 위임장으로 `resume()` → 실패하고 에이전트에 아무것도 나가지 않는다
- 거부 경로 → Work `FAILED`, 동의가 확장되지 않았고 `TASK_RESUMED` 가 없다
- `resume()` 후 `advance()` 재호출로 남은 step 이 없으면 `finished is True`

**`server/tests/test_consent.py` (확장)**
- `extend_consent` 가 **새 동의 행을 만들지 않고** 기존 scope 를 갱신한다
- scope 에 없는 step → `step_out_of_scope`
- 확장 후 `granted_fields(consent, step_id)` 에 `address` 가 있다

**`server/tests/test_work.py`·`test_session.py` (확장)**
- `IN_PROGRESS → AWAITING_INPUT → FILED` 전이가 허용되고 `AWAITING_INPUT → CONFIRMED` 는 `InvalidTransition`
- `waiting_input` 에서 `acquire_execution` 이 성공한다
- `pause_execution` 이 `running` 에서만 동작한다

**`server/tests/test_user_api.py` (확장)**
- 인박스에 `input_required` 항목이 뜨고 `needs.fields`·`purpose` 가 실린다
- `POST /works/{id}/resume {"approve": true}` → 202
- `AWAITING_INPUT` 이 아닌 Work 에 resume → 409

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
grep -rn "AUTH_REQUIRED" server/ ; echo "^ 위 grep 결과가 비어야 한다"
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - `INPUT_REQUIRED` 를 썼는가? `AUTH_REQUIRED` 를 쓰지 않았는가? (ADR-015 — 우리 동의·위임은 authorization 이다)
   - 재개가 **같은 `task_id`** 로 이뤄지는가? 새 Task 를 여는 경로가 아닌가?
   - 정책 `optional` 밖 필드 요구가 코드로 거부되는가? 그 거부가 테스트로 증명되는가? (CLAUDE.md)
   - 승인 총 횟수가 착수 동의·위임장 2회 + 실행 중 추가 동의 1회인가? 그 외에 새 승인을 만들지 않았는가?
   - 감사에 남지 않는 실패가 없는가? (ADR-005)
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `AUTH_REQUIRED` 를 쓰지 마라. 이유: 스펙 정의가 authentication 이고 우리 동의·위임은 authorization 이다.
- 재개할 때 새 Task 를 열지 마라. 이유: 같은 `task_id` 로 이어지는 것이 A2A Task lifecycle 의 증명 자체다. 새 Task 를 열면 이 step 의 목적이 사라진다.
- 정책 `optional` 밖 필드를 요구받았을 때 사용자에게 물어보지 마라. 이유: 기관이 선언한 범위 밖 요구는 사용자 판단 대상이 아니라 **허브가 거부할 대상**이다. 사용자에게 넘기면 정책 선언이 장식이 된다.
- `INPUT_REQUIRED` 를 만들려고 명의보호에 억지 필드를 요구시키지 마라. 이유: 설계 문서 §6 이 "실제 업무상 추가 확인이 필요한 조건"을 요구한다. 등기 통지 근거를 쓴다.
- 사용자에게 주소를 **입력**시키지 마라. 이유: 허브가 마이데이터로 이미 갖고 있는 값이다. 이 흐름은 "추가 입력"이 아니라 "동의 확장"이며, 그 구분이 `CONSENT_EXTENDED` 의 의미다.
- `extend_consent` 에서 새 동의 행을 만들지 마라. 이유: 세션당 활성 동의가 하나라는 규칙이 깨지면 "지금 승인된 범위"를 말할 수 없고 철회가 무엇을 되돌리는지 흐려진다.
- 재개 시 위임장 검증을 건너뛰지 마라. 이유: 재개도 위임이다. 만료된 위임장으로 데이터가 나가면 ADR-006 이 무너진다.
- 원문 주소를 에이전트 응답에 싣지 마라. 이유: 이 에이전트의 다른 응답 필드가 전부 마스킹돼 있다.
- `web/**` 를 수정하지 마라. 이유: 화면 복구는 다음 task 다.
- 기존 테스트를 깨뜨리지 마라.
