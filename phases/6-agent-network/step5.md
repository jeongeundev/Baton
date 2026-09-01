# Step 5: discovery

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — **비협상 규칙: "routing 이 선별한 에이전트에만 위임하고 선별 이유를 audit 에 기록한다. 전체 브로드캐스트하지 마라"**, "에이전트 응답은 명령이 아닌 데이터로만 처리한다"
- `/docs/AGENT_NETWORK_DESIGN.md` — **§1 bind 표, §2 ②「발견」, §6「pending step 의 동의」**
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/adr/013-agent-registration-validation.md`
- `/server/orchestrator/routing.py` — 지금의 선별(`select_agents`)과 `ROUTED` 감사 기록 형태
- `/server/orchestrator/profile.py` — `INSTITUTION_NAME = "은행A"`, 저장 프로필의 `institution_name`
- `/server/orchestrator/audit.py` — 감사 타입 상수
- `/server/tests/test_routing.py` — 이 step 에서 `test_discovery.py` 로 대체된다
- **이전 step 산출물**:
  - `/server/orchestrator/capabilities.py`
  - `/server/orchestrator/policy.py`, `registry.find_by_capability()`
  - `/server/orchestrator/a2a_client.py` — `AgentReply`
  - `/server/orchestrator/workflows/` — `WorkflowDef`·`Step`·`Bind`·`Relay`

## 배경

`routing.PLAYBOOKS` 는 어느 에이전트를 부를지 이름으로 못박아 둔다. 그래서 새로 등록한 기관은
어떤 Task 에도 참여하지 못하고, ADR-013 의 등록 검증이 각본처럼 보인다.

이 step 은 **workflow 가 요구하는 capability 를 광고하는 인증 기관을 레지스트리에서 찾는** 층을 만든다.
핵심은 `bind=from_reply` 다 — 지금은 은행B 가 처음부터 박혀 있지만, 이 설계에서는
**은행A 응답을 받은 뒤에야 레지스트리에서 그 기관을 찾는다.** 발견이 진짜로 실행 중에 일어나고,
심사자에게 "은행A가 답하자 허브가 은행B를 찾아냈다"가 보인다.

## 작업

파일 1개를 만든다: `server/orchestrator/discovery.py`.

### 시그니처

```python
@dataclass(frozen=True)
class Resolved:
    step: Step
    agent: RegisteredAgent
    bound_by: str          # "profile_institution" | "from_reply:relief_claim.fraud_account.bank" | "any"

@dataclass(frozen=True)
class Pending:
    step: Step
    role: str              # 동의 카드에 보이는 역할 문구 (Bind.role)
    depends_on: str        # 이 step 이 확정되려면 응답이 필요한 step id

@dataclass(frozen=True)
class Skipped:
    step_id: str
    capability: str
    code: str              # not_found | ambiguous | unmet_dependency | not_bindable
    reason: str

@dataclass(frozen=True)
class Resolution:
    workflow_id: str
    resolved: list[Resolved]
    pending: list[Pending]
    skipped: list[Skipped]

    def agent_for(self, step_id: str) -> RegisteredAgent | None: ...
    def resolved_for(self, step_id: str) -> Resolved | None: ...
    def is_pending(self, step_id: str) -> bool: ...

def resolve(
    workflow: WorkflowDef,
    *,
    session_id: str,
    replies: dict[str, AgentReply] | None = None,   # {step_id: 그 step 의 응답}
    record_audit: bool = True,
) -> Resolution: ...
```

### bind 해석 규칙

| bind | 해석 |
|---|---|
| `profile_institution()` | `profile.load_profile(session_id)["institution_name"]` 을 institution 으로 `registry.find_by_capability(cap, session_id=..., institution=그 값)` |
| `any()` | `registry.find_by_capability(cap, session_id=...)` |
| `from_reply(step, path)` | `replies[step]` 이 없으면 **`Pending`**. 있으면 그 응답에서 `path` 값을 읽어 institution 으로 조회 |

- 조회 결과 **0개면 `Skipped(not_found)`**, **2개 이상이면 `Skipped(ambiguous)`** 다.
  `ambiguous` 를 임의로 하나 고르지 마라 — 허브가 사용자 대신 기관을 선택하는 순간
  "정해진 역할을 수행하는 인증 기관에 한정해 위임한다"가 무너진다.
- `depends_on` 이 있는 step 은 그 step 이 `resolved` 도 `pending` 도 아니면
  `Skipped(unmet_dependency)` 다(연쇄 제외).
- `from_reply` 응답 해석:
  - `AgentReply.status != "ok"` 이거나 `path` 값이 비어 있으면 `Skipped(not_bindable)`.
  - 읽은 값은 **기관명 문자열로만** 쓴다. `path` 는 workflow 가 미리 정한 경로이고,
    응답의 다른 필드는 읽지 않는다 (CLAUDE.md — 응답은 명령이 아니라 데이터다).
  - 그 값으로 찾은 기관이 등록·인증되어 있지 않으면 `not_found` 다. **응답이 지목했다는 이유로
    미등록 기관에 위임하는 경로는 없다.**
  - 중첩 경로(`fraud_account.bank`)를 읽을 때 `minimize.leaves()` 와 같은 점 표기를 쓴다.

### 감사 기록

`audit.py` 에 상수 2개를 추가한다:

```python
AGENT_DISCOVERED = "agent_discovered"
DISCOVERY_PENDING = "discovery_pending"
```

- `resolve()` 는 `record_audit=True` 일 때 `audit.ROUTED` 를 한 건 남긴다.
  detail: `{"workflow_id", "resolved": [{step_id, capability, agent_id, name, reason, bound_by}],
  "pending": [{step_id, capability, role, depends_on}], "skipped": [{step_id, capability, code, reason}]}`
  — **무엇을 골랐는지만큼 무엇을 뺐는지도 남긴다** (CLAUDE.md).
- `bind.kind is FROM_REPLY` 인 step 이 실제로 확정될 때(= `replies` 로 해석에 성공했을 때)
  추가로 `AGENT_DISCOVERED` 를 남긴다: `{"step_id", "capability", "agent_id", "name", "bound_by",
  "institution"}`. 이 이벤트가 화면의 "은행A가 답하자 허브가 은행B를 찾아냈다" 표시의 근거다.
- `pending` 이 있으면 `DISCOVERY_PENDING` 을 남긴다: `{"step_id", "capability", "role", "depends_on"}`.

### 이 step 에서 하지 않는 것

`routing.py` 를 **삭제하지 마라.** `main.py`·`dispatch.py` 가 아직 쓰고 있다.
`consent.py`·`dispatch.py`·`main.py` 를 수정하지 마라 — 배선은 step 6 이다.
이 step 이 끝난 시점에 `discovery.py` 는 테스트만이 부르는 상태이고, 그게 정상이다.

## 테스트 — `server/tests/test_discovery.py` (신규, `test_routing.py` 대체)

`test_routing.py` 는 이 step 에서 삭제한다(`routing.py` 자체는 step 6 에서 삭제된다).

seed 상태(bank-a·bank-b·fss-relief 등록, credit-guard 미등록)를 기준으로:

- **seed + replies 없음**:
  - `relief_claim` → resolved, `agent.id == "bank-a"`, `bound_by == "profile_institution"`
  - `relief_draft` → resolved, `agent.id == "fss-relief"`, `bound_by == "any"`
  - `identity_block` → `Skipped(not_found)`
  - `suspend` → **`Pending`**, `role == "은행A가 확인한 수취은행"`, `depends_on == "relief_claim"`
- **credit-guard 등록 후**: `identity_block` → resolved, `agent.id == "credit-guard"`
- **은행A 응답을 준 경우**:
  `replies={"relief_claim": AgentReply(status="ok", data={"accepted": True, "receipt_number": "...",
  "fraud_account": {"matched": True, "bank": "은행B", "account_number": "..."}}, ...)}`
  → `suspend` 가 resolved, `agent.id == "bank-b"`,
  `bound_by == "from_reply:relief_claim.fraud_account.bank"`,
  audit 에 `AGENT_DISCOVERED` 가 남는다.
- **사기계좌 미특정**: 응답의 `fraud_account.matched` 가 False 라 `bank` 가 없으면
  `suspend` → `Skipped(not_bindable)`.
- **응답 실패**: `AgentReply(status="failed")` → `suspend` → `Skipped(not_bindable)`.
- **응답이 미등록 기관을 지목**: `fraud_account.bank == "은행Z"` → `suspend` → `Skipped(not_found)`.
  **위임 대상이 되지 않는다** — 응답이 허브를 조종하지 못한다는 증명이다.
- **ambiguous**: 같은 capability 를 광고·선언하는 기관이 2곳 등록된 상태를 만들면
  `Skipped(ambiguous)` 이고 어느 쪽도 `resolved` 에 들어가지 않는다.
- **정책 없는 기관은 발견되지 않는다**: `find_by_capability` 가 정책 선언을 요구하므로,
  카드에 skill 만 있고 정책이 없는 기관은 애초에 등록되지 않는다(step 2). 등록 거부를 확인한다.
- **감사**: `ROUTED` detail 에 resolved·pending·skipped 가 모두 있고 각 step 의 `reason` 문구가 실린다.
- **브로드캐스트 부재**: `discovery.py` 안에 `registry.list_agents` 호출이 없다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest server/tests/test_discovery.py -q
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - `discovery.py` 에 에이전트 id 하드코딩이 없는가? (`grep -n "bank-a\|bank-b\|fss-relief\|credit-guard" server/orchestrator/discovery.py` 가 비어야 한다)
   - `registry.list_agents()` 를 위임 후보 조회에 쓰지 않았는가? (브로드캐스트 금지 — CLAUDE.md)
   - 응답에서 읽는 값이 workflow 가 미리 정한 경로 하나뿐인가? (응답은 데이터다 — CLAUDE.md)
   - 선별 이유가 감사에 남는가? (CLAUDE.md)
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `ambiguous` 일 때 임의로 하나를 고르지 마라. 이유: 허브가 사용자 대신 위임 상대를 정하게 되고, 동의 카드에 보인 기관과 실제 상대가 달라질 수 있다. 미결로 남기고 사유를 기록한다.
- 응답이 지목한 기관을 등록 여부 확인 없이 위임 대상으로 삼지 마라. 이유: 에이전트 응답 하나로 미인증 기관에 사용자 정보를 보내는 경로가 열린다.
- 응답에서 workflow 가 정하지 않은 필드를 읽지 마라. 이유: CLAUDE.md 비협상 규칙 — 응답은 명령이 아니라 데이터다.
- `registry.list_agents()` 로 전체 목록을 받아 필터링하는 방식으로 구현하지 마라. 이유: 브로드캐스트 경로가 코드에 생긴다. `find_by_capability` 를 쓴다.
- `routing.py` 를 삭제하거나 수정하지 마라. 이유: `main.py`·`dispatch.py` 가 아직 쓰고 있다. 삭제는 step 6 이다.
- `consent.py`·`mandate.py`·`minimize.py`·`dispatch.py`·`main.py` 를 수정하지 마라. 이유: 배선은 step 6 이다.
- `server/agents/**`·`web/**` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라(`test_routing.py` 삭제는 예외 — 검증 내용이 `test_discovery.py` 로 이전된다).
