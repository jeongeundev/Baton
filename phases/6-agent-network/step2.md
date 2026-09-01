# Step 2: policy-registry

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — 비협상 규칙 (등록·동의·최소화 안전장치는 결정론적 코드로 강제하고 테스트로 증명한다)
- `/docs/AGENT_NETWORK_DESIGN.md` — §1「정책 확장」, §0 표(레지스트리·탐색 행)
- `/docs/adr/013-agent-registration-validation.md` — 등록 검증이 곧 제품이다
- `/docs/adr/015-agent-delegation-network.md`
- `/server/orchestrator/registry.py` — 지금의 등록·검증·조회 (`ALLOWED_AGENT_PATHS`, `register_agent`, `_skills`)
- `/server/orchestrator/db.py` — `agents` 테이블과 `init_db()` 의 마이그레이션 패턴
- `/server/tests/test_registry.py` — 실 HTTP 로 카드를 해석하는 기존 테스트 방식
- `/server/tests/dummy_agent.py` — 화이트리스트 경로에 임의 카드를 마운트하는 방법
- **이전 step 산출물**:
  - `/server/orchestrator/capabilities.py` — 어휘 검증의 기준
  - `/server/agents/common/policy.py` — `POLICY_EXTENSION_URI`, `policy_extension()`
  - `/server/agents/*/agent.py` — 4개 에이전트의 `POLICY` 선언

## 배경

step 1 에서 에이전트들이 Agent Card 에 정책을 실었다. 이제 허브가 그것을 **읽고, 검증하고, 저장하고,
capability 로 조회**할 수 있어야 한다.

A2A 표준에는 레지스트리도 탐색도 없다([Discussion #741](https://github.com/a2aproject/A2A/discussions/741) 제안 단계).
`find_by_capability()` 는 Baton 이 만드는 층이다.

정책 확장은 표준상 `required=False` 지만, **Baton 등록 심사는 확장 부재를 거부한다.**
"표준은 선택, 레지스트리는 필수" — 이 구분이 "표준에 없는 걸 표준인 척하지 않는" 지점이다.

## 작업

### 1) `server/orchestrator/policy.py` (신규)

```python
POLICY_EXTENSION_URI = "https://baton.dev/ext/data-policy/v1"   # agents/common/policy.py 와 같은 값

@dataclass(frozen=True)
class SkillPolicy:
    capability_id: str
    requires: frozenset[str]
    optional: frozenset[str]
    purpose: str

@dataclass(frozen=True)
class Share:
    field: str
    to: tuple[str, ...]      # ("*",) 또는 capability id 들
    reason: str

@dataclass(frozen=True)
class AgentPolicy:
    skills: dict[str, SkillPolicy]
    shares: dict[str, Share]

    def requires(self, capability_id: str) -> frozenset[str]: ...   # 없으면 frozenset()
    def optional(self, capability_id: str) -> frozenset[str]: ...   # 없으면 frozenset()
    def declares(self, capability_id: str) -> bool: ...
    def may_share(self, field: str, *, to_capability: str) -> bool: ...
        # 선언이 없으면 False. to 가 ("*",) 면 True. 아니면 to_capability 가 목록에 있어야 True.

class PolicyError(Exception):
    """code: policy_missing | policy_invalid | unknown_capability | field_out_of_vocab"""
    def __init__(self, code: str, message: str) -> None: ...

def parse_card_policy(card: AgentCard) -> AgentPolicy: ...   # 검증 포함. 실패는 PolicyError
def to_json(policy: AgentPolicy) -> dict: ...
def from_json(raw: dict) -> AgentPolicy: ...
```

**검증 규칙** — 순서대로, 실패하면 그 자리에서 `PolicyError`:

| code | 조건 |
|---|---|
| `policy_missing` | 카드에 `POLICY_EXTENSION_URI` 확장이 없다 |
| `policy_invalid` | `params` 에 `skills` 객체가 없거나, 항목이 `{requires: list[str], optional: list[str], purpose: str}` 형태가 아니다 |
| `unknown_capability` | `skills` 의 키가 `capabilities.is_known()` 이 아니다 |
| `field_out_of_vocab` | `requires ∪ optional` 이 그 capability 의 `fields_vocab` 을 벗어난다 |
| `policy_invalid` | 같은 capability 에서 `requires ∩ optional ≠ ∅` |
| `policy_missing` | **카드가 광고한 skill 중 capability 어휘에 있는 것이 `skills` 선언에 빠져 있다** |
| `policy_invalid` | `shares` 항목의 `to` 가 비었거나, 원소가 `"*"` 도 아니고 알려진 capability 도 아니다 |

- 마지막에서 두 번째 규칙이 핵심이다: **광고했으면 반드시 정책을 선언해야 한다.**
  이것이 없으면 기관이 능력만 광고하고 데이터 정책은 숨길 수 있다.
- capability 어휘에 **없는** skill(`explain_deadlines`, `check_suspicious_transfer`)은 정책 대상이 아니다.
  선언이 없어도 통과시키고, 선언에 있으면 `unknown_capability` 로 거부한다.
- 확장 읽기는 `a2a.extensions.common.find_extension_by_uri(card, uri)` 를 쓴다.
  `params` 는 protobuf `Struct` 이므로 `google.protobuf.json_format.MessageToDict` 로 dict 를 얻는다.
  카드나 확장을 직접 파싱하는 코드를 새로 쓰지 마라.

### 2) `server/orchestrator/registry.py` (수정)

```python
@dataclass(frozen=True)
class RegisteredAgent:
    ...기존 필드 그대로...
    policy: AgentPolicy          # 새 필드

def find_by_capability(
    capability_id: str, *, session_id: str | None = None, institution: str | None = None
) -> list[RegisteredAgent]: ...
```

- `register_agent()` 의 검증 사슬 **끝**(`duplicate` 검사 직전)에 `parse_card_policy(card)` 를 넣는다.
  `PolicyError` 면 `reject(error.code, str(error))` 로 기존 거부 경로를 그대로 탄다 —
  기업 콘솔이 "왜 거부됐는지"를 그대로 보여주는 구조를 유지한다.
- `find_by_capability` 는 **두 조건을 모두** 만족하는 등록 에이전트를 등록 순으로 돌려준다:
  1. 카드가 그 skill id 를 광고한다 (`skills` 에 있다)
  2. 정책이 그 capability 를 선언했다 (`policy.declares(capability_id)`)
  `institution` 이 주어지면 `agent.institution == institution` 인 것만 남긴다.
- **`list_agents()` 를 위임 대상 조회로 쓰는 경로를 만들지 마라.** 브로드캐스트 금지는 그대로다.
- `ALLOWED_AGENT_PATHS` 는 **그대로 둔다.** 화이트리스트를 카드 `provider.organization` 으로 옮기는 작업은
  이번 task 의 범위 밖이다(심사자에게 보이는 차이가 없는 리팩터링).

### 3) `server/orchestrator/db.py` (수정)

`agents` 테이블에 `policy TEXT NOT NULL DEFAULT '{}'` 컬럼을 추가한다.
`init_db()` 의 기존 마이그레이션 패턴(`PRAGMA table_info` → `ALTER TABLE`)을 따른다.

**컬럼을 추가한 직후 기존 `agents` 행을 전부 삭제한다.** 이유는 아래 두 가지다:
- 정책 없이 등록된 기존 행은 이제 등록 심사를 통과할 수 없는 상태다. 남겨두면 `find_by_capability` 가
  정책이 빈 에이전트를 돌려주고, "정책 없는 기관은 위임받지 못한다"는 주장이 데이터에서 깨진다.
- seed 3곳은 서버 재기동 시 `seed_registry()` 가 다시 등록한다.

세션 소유로 등록된 credit-guard 는 사라지고 심사자가 다시 등록해야 한다 — 데모 DB 이므로 허용한다.

### 4) 테스트

**`server/tests/test_policy.py` (신규)**
- `parse_card_policy` 가 4개 에이전트 카드에서 정책을 읽고 `requires`/`optional`/`shares` 가 선언대로다.
- 확장 없는 카드(`build_agent_card(...)` 에 `extensions` 미지정) → `policy_missing`
- `skills` 에 어휘 밖 capability(`"steal_everything"`) 를 넣은 카드 → `unknown_capability`
- `requires` 에 어휘 밖 필드(`"secret"`) 를 넣은 카드 → `field_out_of_vocab`
- `requires` 와 `optional` 에 같은 필드를 넣은 카드 → `policy_invalid`
- **capability 어휘에 있는 skill 을 광고하면서 정책에서 뺀 카드 → `policy_missing`**
- `shares` 의 `to` 에 알 수 없는 값을 넣은 카드 → `policy_invalid`
- `may_share("fraud_account.account_number", to_capability="suspend_fraud_account")` → True
- `may_share("fraud_account.account_number", to_capability="draft_relief_application")` → **False**
- `may_share("victim_name", to_capability="suspend_fraud_account")` → **False** (선언이 없으면 금지)
- `to_json` → `from_json` 왕복이 같은 값을 준다

**`server/tests/test_registry.py` (확장)**
- seed 3곳이 정책과 함께 등록되고 `agents.policy` 가 비어 있지 않다.
- **정책 없는 카드를 화이트리스트 경로(`/agents/credit-guard`)에 마운트해 등록 시도 → `policy_missing` 거부
  + audit `AGENT_REGISTRATION_REJECTED`.** (`dummy_agent.py` 의 조립 방식을 참고해 테스트 앱을 만든다)
- `find_by_capability("file_relief_claim")` → `[bank-a]`
- `find_by_capability("suspend_fraud_account", institution="은행B")` → `[bank-b]`
- `find_by_capability("suspend_fraud_account", institution="은행A")` → `[]`
- `find_by_capability("register_identity_theft_block")` → `[]` (seed 에 credit-guard 가 없다)
- credit-guard 등록 후 같은 조회 → `[credit-guard]`
- `find_by_capability("explain_deadlines")` → `[]` (어휘 밖 skill 은 조회되지 않는다)

기존 테스트 전부 통과해야 한다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest server/tests/test_policy.py server/tests/test_registry.py -q
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 카드·확장 읽기에 `a2a-sdk` 를 썼는가? (자체 파서 금지 — ADR-001)
   - 등록 검증이 결정론적 코드인가? (LLM 판단 금지 — CLAUDE.md)
   - 거부가 예외가 아니라 사유 코드로 나가는가? (기업 콘솔이 사유를 보여준다 — ADR-011·013)
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `minimize.py`·`dispatch.py`·`routing.py`·`consent.py`·`main.py` 를 수정하지 마라. 이유: 배선은 step 6 이다. `find_by_capability` 는 이 step 에서 아직 아무도 부르지 않는다.
- 정책 검증을 건너뛰는 등록 경로(`skip_policy=True`, seed 예외 등)를 만들지 마라. 이유: 우회 경로가 하나라도 있으면 "등록 심사가 정책을 강제한다"가 무너진다. seed 도 같은 경로를 탄다.
- `ALLOWED_AGENT_PATHS` 를 바꾸거나 `provider.organization` 기반으로 옮기지 마라. 이유: 이번 task 의 범위 밖으로 확정된 항목이다.
- `list_agents()` 를 capability 조회에 재사용해 전체 목록을 위임 후보로 노출하지 마라. 이유: CLAUDE.md 비협상 규칙 — 브로드캐스트 금지.
- `policy` 컬럼을 nullable 로 두고 `None` 을 허용하지 마라. 이유: "정책 없는 에이전트"라는 상태가 코드에 남으면 모든 호출부가 그 분기를 떠안는다.
- `server/agents/**`·`web/**` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
