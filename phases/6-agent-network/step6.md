# Step 6: hub-rewire

이 task 에서 가장 큰 step 이다. **허브가 "에이전트 단위"로 말하던 것을 "workflow step 단위"로 바꾼다.**
쪼갤 수 없는 이유는 `suspend` step 하나다: 그 step 은 실행 중에야 기관이 정해지므로,
동의·위임장이 step 을 키로 쓰지 않으면 `require_consent` 를 통과할 방법이 아예 없다.
그래서 consent·mandate·minimize·dispatch·main 이 함께 간다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — **비협상 규칙 전부.** 특히 브로드캐스트 금지, 결정론적 안전장치, 응답은 데이터, A2A만, 웨이브 병렬
- `/docs/AGENT_NETWORK_DESIGN.md` — **§2 End-to-end 흐름(①~⑤), §3 모듈별 변경 표, §6 pending step 의 동의**
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/adr/014-wave-dispatch-relay.md` — 웨이브 병렬 + 허브 중계
- `/docs/adr/009-parallel-emergency-dispatch.md` — 웨이브 안은 반드시 동시 실행
- `/docs/adr/006-deterministic-consent-mandate.md` — 승인 2회, 우회 경로 없음
- `/docs/PROCESS.md` — 시한 통합표(T1)
- `/server/orchestrator/consent.py`, `mandate.py`, `minimize.py`, `dispatch.py`, `main.py`, `diagnosis.py`, `db.py`, `audit.py`, `work.py`
- `/server/orchestrator/routing.py`, `claim.py` — **이 step 에서 삭제된다**
- **이전 step 산출물**: `capabilities.py`, `policy.py`, `registry.find_by_capability()`,
  `a2a_client.open_task()`, `workflows/`(`WorkflowDef`·`Step`·`Bind`·`Relay`·`payload_paths`), `discovery.py`

## 설계 결정 (확정됨 — 재검토하지 마라)

1. **동의·위임장의 키는 `step_id` 다.** `agent_id` 가 아니다.
2. **pending step 은 역할 단위 사전 동의로 받는다.** 실제 기관이 확정되는 순간 허브가 등록 상태·
   capability·정책을 재검증하고 `AGENT_DISCOVERED` 로 감사에 남기되, **추가 승인은 요구하지 않는다.**
   골든타임 시나리오에서 승인이 한 번 더 끼면 UX 가 끊긴다. 승인은 2회를 유지한다 (ADR-006).
3. **중계 필드는 소스 기관의 `shares` 선언으로 검사한다.** `shares.to` 는 `"*"` 또는 capability id 다.
4. `INPUT_REQUIRED` 처리는 **이 step 이 아니라 step 7** 이다. 여기서는 `advance()` 가 그 상태를
   받으면 그 위임 하나를 FAILED 로 닫고 넘어가면 된다(정상 플로우에서는 발생하지 않는다).

## 작업

### 1) `server/orchestrator/consent.py`

```python
def build_consent_scope(
    resolution: Resolution, *, payload_paths: dict[str, frozenset[str]]
) -> dict: ...

def require_consent(*, session_id: str, step_id: str, agent_id: str) -> Consent: ...
def granted_fields(consent: Consent, step_id: str) -> frozenset[str]: ...
```

scope 구조:

```python
{
  "workflow_id": "fraud_emergency",
  "steps": [
    {"step_id": "relief_claim", "capability": "file_relief_claim",
     "capability_name": "피해구제 신청 접수",
     "binding": "resolved", "agent_id": "bank-a", "agent_name": "...",
     "role": None, "reason": "…법 제3조제1항…",
     "fields": ["victim_name", ...]},
    {"step_id": "suspend", "capability": "suspend_fraud_account",
     "capability_name": "사기계좌 지급정지 요청",
     "binding": "pending", "agent_id": None, "agent_name": None,
     "role": "은행A가 확인한 수취은행", "reason": "…법 제3조제4항…",
     "fields": ["requester_institution", "requester_receipt_number", "target_account.bank", ...]}
  ]
}
```

- **`fields` 의 출처가 binding 에 따라 다르다:**
  - `resolved`: 그 기관이 카드에 선언한 `policy.requires(capability)` — **기관이 요구한 것**이다.
    이것이 이 task 의 핵심 전환이다. 허브의 `AGENT_FIELD_SCOPES` 가 아니다.
  - `pending`: 기관이 미정이라 정책을 읽을 수 없다. `payload_paths[step_id]`
    (payload builder 산출 + relay 타깃 + `institution_to`)를 **허브가 보낼 수 있는 상한**으로 쓴다.
    실제 전송 때 확정된 기관의 `requires` 와 다시 교집합되므로 실제로 나가는 것은 이보다 적거나 같다.
- `skipped` step 은 scope 에 넣지 마라. 동의할 대상이 아니다.
- `require_consent(step_id=..., agent_id=...)`:
  - 활성 동의가 없으면 `no_consent`, 철회됐으면 `revoked` (기존 코드 유지)
  - scope 에 그 `step_id` 가 없으면 **`step_out_of_scope`**
  - 그 항목이 `binding == "resolved"` 인데 `agent_id` 가 다르면 **`agent_mismatch`**
    (동의 카드에 보인 기관과 실제로 부르는 기관이 다르면 막는다)
  - `binding == "pending"` 이면 `agent_id` 는 무엇이든 통과한다 — **역할 단위 사전 동의**다.
    확정된 기관의 검증(등록·capability·정책)은 `dispatch` 가 별도로 한다.
- 기존 `ConsentError` 코드 목록 docstring 을 갱신하라.
- `grant_consent`·`revoke_consent`·`get_active_consent` 의 동작(세션당 활성 동의 1개, 감사 기록)은
  그대로 유지한다. 우회 인자를 만들지 마라.
- `extend_consent()` 는 **step 7 에서 추가한다.** 여기서 만들지 마라.

### 2) `server/orchestrator/mandate.py`

```python
def issue_mandate(*, session_id: str, grants: dict[str, str], ttl_minutes: int = DEFAULT_TTL_MINUTES) -> Mandate:
    """grants 는 {step_id: capability_id} 다."""

def verify_mandate(mandate_id: str, *, session_id: str, step_id: str, capability: str) -> Mandate: ...
```

- 사유 코드를 `agent_out_of_scope` → **`step_out_of_scope`**, `action_out_of_scope` → **`capability_out_of_scope`**
  로 바꾼다.
- 검사 순서(서명 → 세션 → 철회 → 만료 → 범위)와 서명 방식은 **그대로 유지**한다.
  거부를 호출자의 `session_id` 에 기록하는 것도 그대로다.
- `MANDATE_ISSUED` 감사의 `grants` 는 새 구조 그대로 남긴다.

### 3) `server/orchestrator/minimize.py`

```python
def filter_payload(
    payload: dict, *, requires: frozenset[str], consent_fields: frozenset[str],
    session_id: str, agent_id: str, step_id: str,
) -> dict: ...
```

- **`AGENT_FIELD_SCOPES` 상수를 삭제한다.** 두 겹 교집합의 한쪽 축이 이제 기관의 정책에서 온다.
- 통과 조건은 그대로 두 겹이다: `path in (requires & consent_fields)` **그리고**
  값이 컨테이너(list·tuple·set)가 아닐 것. `CONTAINER_TYPES` 와 그 이유(경로 하나 뒤에 내용이
  숨는다)는 유지한다.
- `FIELD_BLOCKED` 감사에 `step_id` 를 추가한다. 값이 아니라 **경로만** 남기는 것은 그대로다.
- `leaves()` 와 `_put()` 은 그대로 둔다. 다른 모듈이 쓴다.
- 파일 상단 docstring 에서 "범위표는 허브가 정한다"는 서술을 "요구 범위는 기관이 카드로 선언한다"로 갱신하라.

### 4) `server/orchestrator/db.py`

`SCHEMA` 에 `delegations` 테이블을 추가한다:

```sql
CREATE TABLE IF NOT EXISTS delegations (
    id             TEXT PRIMARY KEY,
    session_id     TEXT NOT NULL,
    work_id        TEXT NOT NULL,
    workflow_id    TEXT NOT NULL,
    step_id        TEXT NOT NULL,
    agent_id       TEXT NOT NULL,
    capability_id  TEXT NOT NULL,
    a2a_task_id    TEXT,
    a2a_context_id TEXT,
    state          TEXT NOT NULL,     -- open | completed | failed | awaiting_input(step 7)
    sent_fields    TEXT NOT NULL,     -- JSON 배열 (경로만)
    blocked_fields TEXT NOT NULL,     -- JSON 배열 (경로만)
    needs          TEXT,              -- JSON | NULL (step 7)
    reply          TEXT,              -- JSON | NULL (응답 봉투의 data)
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_delegations_step
    ON delegations (session_id, workflow_id, step_id);
```

`works` 에 `workflow_id TEXT` 컬럼을 추가한다(`init_db()` 의 기존 `PRAGMA table_info` → `ALTER TABLE` 패턴).

**`sent_fields`·`blocked_fields`·`reply` 에 값이 아닌 것을 넣지 마라** — `sent_fields` 는 경로 목록이고,
`reply` 는 에이전트가 돌려준 봉투의 `data` 다(사기계좌 번호 제거 후 — 아래 dispatch 참고).

### 5) `server/orchestrator/dispatch.py` — `advance()` 상태 기계

```python
@dataclass(frozen=True)
class AdvanceOutcome:
    resolution: Resolution
    replies: dict[str, AgentReply]      # {step_id: reply} — 외부 노출용(사기계좌 번호 제거됨)
    works: list[Work]
    receipts: dict[str, str]            # {step_id: 접수번호}
    finished: bool                      # 더 실행할 step 이 없다

async def advance(
    *, session_id: str, workflow: WorkflowDef, mandate_id: str, http_client: httpx.AsyncClient
) -> AdvanceOutcome: ...
```

**동작:**

1. `delegations` 에서 이 세션·workflow 의 기존 위임 상태를 읽어 `replies`(완료된 step 의 응답)를 복원한다.
2. 루프:
   a. `discovery.resolve(workflow, session_id=..., replies=replies)` 로 현재 시점의 발견을 한다.
   b. **실행 가능한 step** = `resolved` 이고, `delegations` 에 아직 행이 없고,
      `depends_on` 이 `completed` 인 것.
   c. 없으면 루프 종료.
   d. 있으면 **그 전부를 `asyncio.gather` 로 동시에** 실행한다. 이것이 하나의 웨이브다.
   e. 결과를 `delegations`·`works` 에 반영하고 `replies` 에 넣은 뒤 (a) 로 돌아간다.

**웨이브 안은 반드시 동시 실행이다** (ADR-009·014). 순차로 돌리면 이 제품의 유일한 구조적
차별점이 코드에서 부정된다. `return_exceptions=True` 로 격리하고, 예외가 올라온 위임도
Work 를 FAILED 로 닫고 `DELEGATION_FAILED` 를 남긴다(기존 `_delegate`/`_crashed` 의 격리 구조를 유지하라).

**위임 1건의 순서** — 어느 하나라도 막히면 요청은 나가지 않는다:

1. `consent.require_consent(session_id=..., step_id=step.id, agent_id=agent.id)`
2. `mandate.verify_mandate(mandate_id, session_id=..., step_id=step.id, capability=step.capability)`
3. **확정 기관 재검증**(pending 이었던 step 만): 그 기관이 등록돼 있고, capability 를 광고하며,
   정책이 그것을 선언하는가. `discovery` 가 이미 보장하지만 위임 직전에 한 번 더 확인한다.
4. `payload = step.payload(ctx)`
5. **중계**(`step.relay` 가 있으면):
   - `institution_to` 에는 **소스 step 에이전트의 `registry` institution** 을 넣는다.
     응답에서 읽지 마라 — 에이전트가 자기 이름을 사칭할 수 있다.
   - `fields` 의 각 `(source_path → target_path)` 마다:
     `source_agent.policy.may_share(source_path, to_capability=step.capability)` 를 검사한다.
     **False 면 그 필드는 중계하지 않고 `POLICY_BLOCKED` 를 감사에 남긴다.**
     detail: `{"from_step", "to_step", "field", "to_capability", "reason": "소스 기관이 이 필드의 재공유를 선언하지 않았다"}`
   - 소스 응답에서 값을 읽지 못하면(접수되지 않았거나 값이 없으면) 그 위임을 `relay_source_failed` 로 막는다.
   - `RELAY_STARTED` 감사는 유지한다. `carried` 는 **실제로 중계된 필드**만 적는다.
6. `filtered = minimize.filter_payload(payload, requires=agent.policy.requires(step.capability),
   consent_fields=consent.granted_fields(granted, step.id), ...)`
7. `step.structured_only` 면 기존 `_structured_payload_is_valid` 와 같은 검사를 한다
   (허용 경로의 값이 전부 스칼라인가). 판정 기준의 `allowed` 를 `requires & consent_fields` 로 바꾼다.
8. Work 를 열고(`WorkKind.DELEGATION`, `IN_PROGRESS`) `DELEGATION_STARTED` 를 남긴다.
   detail 에 `step_id`·`capability`·`reason`·`wave`·`fields`(경로만).
9. `a2a_client.open_task(agent=..., skill_id=step.capability, payload=filtered, ...)`
10. 응답 처리:
    - `status == "ok"` 이고 `data.accepted is not False` 이고
      (capability 에 `receipt_key` 가 있으면 그 값이 있을 것) → Work `FILED`,
      `detail_patch` 에 `receipt_number`·`elapsed_ms`·`result_type`(= `capabilities.get(cap).result_type`).
      `DELEGATION_SUCCEEDED`.
    - 그 밖은 Work `FAILED` + `DELEGATION_FAILED`. 실패 사유는 봉투의 `code`·`message` 만 옮긴다
      (에이전트의 업무 데이터를 허브의 판단에 쓰지 않는다).
    - `status == "input_required"` → 이 step 에서는 **`FAILED`** 로 닫는다(step 7 에서 바뀐다).
    - `TASK_STATE_CHANGED` 감사를 남긴다: `{"step_id", "agent_id", "a2a_task_id", "state"}`.
11. `step.deadline_spec` 이 있고 접수에 성공했으면 시한 Work 를 만든다.
    기존 `_create_deadline_work` 와 `_basis_date` 를 그대로 쓰되 `DEADLINE_SOURCE`(agent_id) 대신
    `step.deadline_spec` 으로 판단한다. **일수는 `work.DEADLINE_SPECS` 가 단일 진실이고
    응답의 `days` 는 읽지 않는다.** 기산일을 읽지 못하면 `DEADLINE_BASIS_UNREADABLE` 만 남긴다.

**삭제할 상수·함수**: `RECEIPT_KEYS`, `RESULT_TYPES`, `RELAY_SOURCE`, `RELAY_TARGET`, `RELAYED_FIELDS`,
`DEADLINE_SOURCE`, `DEADLINE_SPEC_ID`, `build_bank_b_payload`, `build_waves`, `dispatch_all`,
`DispatchOutcome`. 접수번호 키와 결과 유형은 `capabilities` 에서 온다.

**유지할 것**: `_public_reply`/`_without_fraud_account_number`(사기계좌 번호는 중계에만 쓰고 외부
결과에서 제거), 실패 격리 구조, 감사 누락 없음(ADR-005).

### 6) `server/orchestrator/diagnosis.py`

`diagnose()` 가 `workflows.all_workflows()` 를 순회해 각 `trigger(stored)` 를 부른다.
성립한 workflow 마다 진단 Work 를 만들고 **`detail` 과 Work 에 `workflow_id` 를 남긴다**.
어느 것도 성립하지 않으면 지금처럼 "이상 없음" 카드를 만들고 Work 는 만들지 않는다.
`DIAGNOSED` 감사 detail 에 `workflow_id` 를 추가한다.

`DiagnosisResult` 는 지금처럼 카드 1개·Work 1개를 돌려주되(현재 성립하는 workflow 는 하나뿐),
첫 번째 성립 workflow 를 쓴다. **여러 workflow 를 동시에 처리하는 구조를 지금 만들지 마라** —
쓰이지 않는 추상화다.

### 7) `server/orchestrator/audit.py`

추가: `POLICY_BLOCKED = "policy_blocked"`, `TASK_STATE_CHANGED = "task_state_changed"`.
(`AGENT_DISCOVERED`·`DISCOVERY_PENDING` 은 step 5 에서 추가됐다.)

### 8) `server/orchestrator/main.py`

- `GET /sessions/{id}/consent-card?workflow_id=fraud_emergency` (기본값 `fraud_emergency`)
  응답: `{"workflow_id", "title", "steps": [...scope.steps...], "skipped": [...], "scope": {...},
  "fraud_types": {...}}`. `situation` 쿼리를 `workflow_id` 로 바꾼다.
  `fraud_types` 는 `workflows.fraud_emergency.FRAUD_TYPES` 에서 온다.
- `POST /sessions/{id}/consent?workflow_id=...` — 동의 카드와 **같은 workflow 로 다시 발견**해 scope 를 만든다
  (화면에 보인 것과 나갈 것이 같아야 한다). `scope` 에 `fraud_type` 을 얹는 기존 방식은 유지.
- `POST /sessions/{id}/mandate` — `grants = {step["step_id"]: step["capability"] for step in scope["steps"]}`
- `POST /sessions/{id}/dispatch` — `advance()` 를 백그라운드 태스크로 부른다.
  선행 `verify_mandate` 루프도 `step_id`·`capability` 기준으로 바꾼다.
  응답의 `{"started": True, "agents": [...]}` 는 `{"started": True, "steps": [step_id...]}` 로 바꾼다.
- `_delegation_fields`·`_agent_missing` 등 헬퍼를 새 구조에 맞춘다.
- `routing.RoutingError` 예외 핸들러를 `workflows.UnknownWorkflow` / `discovery` 의 예외로 교체한다.
- `claim` import 를 제거한다.

### 9) 삭제

`server/orchestrator/routing.py`, `server/orchestrator/claim.py` 를 **삭제한다.**
남은 import 가 없는지 확인하라(`grep -rn "import routing\|import claim\|from server.orchestrator import.*claim" server/`).

## 테스트

기존 테스트를 새 구조로 갱신한다. **삭제하지 말고 옮겨라** — 지금 통과하는 성질이
새 구조에서도 성립하는지가 이 step 의 유일한 안전망이다.

- `test_dispatch.py` — `dispatch_all` → `advance()` 기준으로 재작성. 최소한 다음을 유지·추가:
  - 웨이브 0 이 **동시에** 나간다(gather 사용 확인 — 예: 각 에이전트가 응답을 지연시키는 테스트
    에이전트로 총 소요가 합이 아니라 최대에 가까움을 확인하거나, 호출 시작 시각을 기록해 겹침을 확인)
  - 은행A 응답 후에야 `suspend` 가 나간다
  - 동의 없음·위임장 없음·범위 밖 step 이면 요청이 **나가지 않고** Work 가 FAILED 로 남는다
  - `shares` 선언이 없는 필드는 중계되지 않고 `POLICY_BLOCKED` 가 남는다
  - `requester_institution` 이 응답이 아니라 레지스트리 institution 에서 온다
  - 한 기관이 죽어도 나머지 기관의 접수가 진행된다
  - 접수번호 없는 응답은 FILED 가 아니다
  - 사기계좌 번호가 외부 결과에서 제거된다
  - T1 시한 Work 가 만들어지고, 기산일을 읽지 못하면 `DEADLINE_BASIS_UNREADABLE` 만 남는다
- `test_consent.py` — step 단위 scope, `step_out_of_scope`, `agent_mismatch`,
  pending step 이 아무 기관이나 통과시키는 것, resolved step 의 fields 가 **기관 정책에서** 온 것
- `test_mandate.py` — `step_id`·`capability` 기준, 서명·만료·철회 동작 유지
- `test_minimize.py` — `requires ∩ consent_fields` 두 겹, 컨테이너 차단, 모르는 필드 차단,
  `FIELD_BLOCKED` 에 값이 아니라 경로만 남는 것
- `test_main.py`·`test_user_api.py`·`test_flow_api.py`·`test_company_api.py` — 새 응답 형태
- **`test_capabilities.py` — 반드시 갱신하라.** 이 파일에는 `minimize.AGENT_FIELD_SCOPES`·
  `dispatch.RECEIPT_KEYS`·`dispatch.RESULT_TYPES` 와 값을 대조하는 테스트가 있는데,
  이 step 이 그 상수들을 삭제하므로 그대로 두면 import 에러가 난다.
  **대조 테스트를 "명시적 기대값 고정" 테스트로 바꿔라** — 각 capability 의 `fields_vocab`·
  `receipt_key`·`result_type` 기대값을 테스트 파일에 직접 적는다. 삭제하지 마라:
  이 값들은 이제 어디에도 대조 대상이 없으므로 테스트가 유일한 고정점이다.
- `test_journey.py` — 이 step 에서는 **통과만 시켜라.** 전면 재작성은 step 8 이다.
- `test_routing.py`·`test_claim.py` 는 이미 step 4·5 에서 삭제됐다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
grep -rn "AGENT_FIELD_SCOPES\|RELAYED_FIELDS\|RECEIPT_KEYS\|PLAYBOOKS\|dispatch_all" server/ ; echo "^ 위 grep 결과가 비어야 한다"
test ! -f server/orchestrator/routing.py && test ! -f server/orchestrator/claim.py && echo "삭제 확인"
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - **웨이브 안이 `asyncio.gather` 로 동시 실행되는가?** (ADR-009·014 — 순차 실행은 이 제품의 차별점을 부정한다)
   - 위임 대상이 `discovery` 가 확정한 것뿐인가? 레지스트리 전체를 훑는 경로가 없는가? (CLAUDE.md)
   - 동의·위임장·최소화를 우회하는 인자나 경로가 없는가? (ADR-006)
   - 중계 필드 범위가 허브 상수가 아니라 소스 기관의 `shares` 에서 오는가?
   - 요청 주체 기관명이 응답이 아니라 레지스트리에서 오는가?
   - 감사에 남지 않는 실패가 없는가? (ADR-005)
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 웨이브 안을 순차 실행(`for` + `await`)으로 만들지 마라. 이유: ADR-009·014 의 웨이브 병렬이 이 제품의 유일한 구조적 차별점이고, 골든타임 서사가 코드에서 부정된다. 웨이브 안은 `asyncio.gather` 다.
- pending step 확정 시 사용자에게 추가 승인을 요구하지 마라. 이유: 승인 2회 유지가 확정 결정이다 (ADR-006, 설계 문서 §6). 대신 등록·capability·정책을 재검증하고 `AGENT_DISCOVERED` 로 남긴다.
- 요청 주체 기관명을 에이전트 응답에서 읽지 마라. 이유: 에이전트가 자기 이름을 사칭할 수 있다. 레지스트리가 등록 시 화이트리스트에서 확정한 값을 쓴다.
- `shares` 선언이 없는 필드를 중계하지 마라. 이유: 그 필드를 그 상대에게 넘겨도 되는지는 소스 기관이 정하는 것이고, 허브가 정하면 이번 task 의 전제가 무너진다. 차단은 `POLICY_BLOCKED` 로 남긴다.
- `advance()` 에 "동의 검사를 건너뛴다" 같은 인자를 만들지 마라. 이유: 우회 경로가 하나라도 있으면 ADR-006 의 주장 전체가 무력화된다.
- 응답의 자유 텍스트나 workflow 가 정하지 않은 필드를 읽어 다음 행동을 정하지 마라. 이유: CLAUDE.md 비협상 규칙.
- `INPUT_REQUIRED` 재개 로직·`extend_consent`·`AWAITING_INPUT`·`waiting_input` 을 이 step 에서 만들지 마라. 이유: step 7 이다. 여기서 반쯤 만들면 두 step 의 변경이 뒤섞여 실패 지점을 찾을 수 없다.
- 실패를 조용히 넘기지 마라. 이유: 감사 로그에 남지 않는 실패는 없다 (ADR-005).
- `test_journey.py` 를 삭제하지 마라. 이유: step 8 에서 전면 재작성한다. 지금은 통과만 시킨다.
- `web/**` 를 수정하지 마라. 이유: 이 step 이후 web 은 빌드·테스트는 통과하지만 실제 화면은 새 API 응답을 못 읽는 상태가 된다. 복구는 다음 task 다.
- 기존 테스트를 삭제해서 통과시키지 마라. 새 구조로 옮겨라.
