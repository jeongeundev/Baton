# Step 4: workflow-def

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — 비협상 규칙
- `/docs/AGENT_NETWORK_DESIGN.md` — **§1「Workflow 정의」와 bind 표, §4「검증 기준」이 이 step 의 설계 근거다**
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/adr/014-wave-dispatch-relay.md` — 웨이브 병렬 + 허브 중계
- `/docs/adr/012-fraud-golden-time-scenario.md` — 첫 workflow 의 시나리오
- `/docs/PROCESS.md` — 법정 서식·시한·절차 주체
- `/server/orchestrator/claim.py` — **payload builder 4개(`_bank_a`·`_fss_relief`·`_credit_guard`·`_bank_b`)와 `FRAUD_TYPES`. 이 step 에서 여기로 옮겨진다**
- `/server/orchestrator/routing.py` — `PLAYBOOKS` 의 `reason` 문구 4개(그대로 옮긴다)
- `/server/orchestrator/dispatch.py` — `RELAYED_FIELDS`·`build_bank_b_payload`·`DEADLINE_SPEC_ID`(중계·시한 선언의 출처)
- `/server/orchestrator/diagnosis.py` — **신호 계산 로직 전부. 이 step 에서 여기로 옮겨진다**
- `/server/orchestrator/profile.py` — `INSTITUTION_NAME`, 저장 프로필의 형태
- `/server/orchestrator/work.py` — `DEADLINE_SPECS`(T1)
- **이전 step 산출물**: `/server/orchestrator/capabilities.py`

## 배경

지금 하나의 대응 절차가 **네 파일에 흩어져 있다**: `routing.PLAYBOOKS`(누구에게), `claim.build_payloads`(무엇을),
`dispatch` 의 중계·시한 상수(어떤 순서로), `diagnosis` 의 신호 규칙(언제).
그리고 그 중 `routing` 은 에이전트 이름을 하드코딩한다.

이 step 은 그 넷을 **workflow 파일 하나**로 모은다. 에이전트 이름은 어디에도 없고 capability 만 있다.
`docs/AGENT_NETWORK_DESIGN.md` §4 의 검증 기준 — "workflow 파일 하나와 에이전트 스킬·정책 추가만으로
다른 기관 조합이 발견·실행되고 `server/orchestrator/` 나머지 diff 가 0" — 이 성립하려면
workflow 가 자기 절차를 온전히 소유해야 한다.

## 작업

`server/orchestrator/workflows/` 패키지를 만든다.

### 1) `workflows/__init__.py` — 타입과 레지스트리

```python
class BindKind(StrEnum):
    PROFILE_INSTITUTION = "profile_institution"
    FROM_REPLY = "from_reply"
    ANY = "any"

@dataclass(frozen=True)
class Bind:
    kind: BindKind
    from_step: str | None = None
    path: str | None = None       # 앞 step 응답에서 기관명을 읽을 잎 경로
    role: str | None = None       # pending 일 때 동의 카드에 보이는 역할 문구

    @staticmethod
    def profile_institution() -> "Bind": ...
    @staticmethod
    def from_reply(step_id: str, path: str, *, role: str) -> "Bind": ...
    @staticmethod
    def any() -> "Bind": ...

@dataclass(frozen=True)
class Relay:
    from_step: str
    fields: dict[str, str]              # 소스 응답 잎 경로 → 타깃 payload 잎 경로
    institution_to: str | None = None   # 소스 기관명을 넣을 타깃 payload 경로

@dataclass(frozen=True)
class Step:
    id: str
    capability: str
    bind: Bind
    reason: str                                    # 동의 카드·감사에 그대로 나가는 법적 근거 문구
    payload: Callable[["PayloadContext"], dict]
    depends_on: str | None = None                  # step id 다. agent_id 가 아니다.
    relay: Relay | None = None
    structured_only: bool = False
    deadline_spec: str | None = None               # work.DEADLINE_SPECS 의 키

@dataclass(frozen=True)
class PayloadContext:
    session_id: str
    profile: dict          # profile.load_profile() 결과
    transaction: dict      # 진단 카드의 지목 거래
    fraud_type: dict       # 이 workflow 가 정의한 유형 항목

@dataclass(frozen=True)
class WorkflowDef:
    id: str
    title: str
    trigger: Callable[[dict], dict | None]   # 저장 프로필 → 진단 카드 | None
    steps: tuple[Step, ...]

    def step(self, step_id: str) -> Step: ...          # 없으면 KeyError
    def dependents_of(self, step_id: str) -> tuple[Step, ...]: ...

WORKFLOWS: dict[str, WorkflowDef] = {...}

def get(workflow_id: str) -> WorkflowDef: ...          # 없으면 UnknownWorkflow
def all_workflows() -> list[WorkflowDef]: ...
def payload_paths(workflow: WorkflowDef, context: PayloadContext) -> dict[str, frozenset[str]]: ...
    # {step_id: 그 step 의 payload builder 가 만드는 잎 경로 집합}. 동의 카드가 pending step 의
    # 필드 범위를 계산하는 데 쓴다. relay 타깃과 institution_to 경로도 합쳐서 돌려준다.
```

`payload_paths` 는 각 step 의 `payload(context)` 를 실제로 돌려 잎 경로를 모은다.
잎 경로 계산은 `minimize.leaves()` 를 재사용하라 — 같은 표기를 두 곳에서 다르게 만들면
동의 카드에 보인 것과 실제로 나가는 것이 어긋난다.

**정의 무결성 검증 함수를 두어라** (모듈 import 시점 또는 `get()` 에서 호출):
step id 유일, `depends_on`·`relay.from_step` 이 존재하는 step id, `capability` 가
`capabilities.is_known()`, 의존 순환 없음. 위반은 `ValueError` 로 즉시 터뜨린다 —
선언 오류를 조용히 넘기면 실행 중에 이상한 웨이브가 나온다.

### 2) `workflows/fraud_emergency.py`

#### (a) 진단 로직 이전

`diagnosis.py` 에서 **신호 계산 전부**를 이 파일로 옮긴다:
`WITHDRAWAL`, `RECURRING_CLASS`, `OUTLIER_MULTIPLIER`, `MIN_SIGNALS`, `SIGNAL_LABELS`,
`_flag`, `_signals`, `_signal`, `_memo_count`, `_card`, `_transaction`, `_confidence`,
`_summary`, `_occurred_at`, `format_krw`, `mask_counterparty`.

```python
def detect_fraud_transfer(stored: dict) -> dict | None:
    """저장 프로필에서 이상거래를 찾아 진단 카드를 만든다. 성립하지 않으면 None."""
```

- 기존 `diagnose()` 가 하던 계산(withdrawals 필터 → base_date → `_flag` → `_card`)을 그대로 한다.
- **카드가 `suspicious=False` 면 `None` 을 돌려준다.** 지금 `diagnose()` 는 "이상 없음" 카드도
  돌려주는데, trigger 는 "이 workflow 가 성립하는가"를 답하는 함수이므로 `None` 이 맞다.
  "이상 없음" 카드를 만드는 책임은 step 6 에서 `diagnosis.py` 가 갖는다.
- 카드의 구조·문구·값은 **한 글자도 바꾸지 마라.** `test_diagnosis.py` 와 web `DiagnosisCard` 가
  이 구조를 읽는다.

`diagnosis.py` 는 이 함수를 import 해서 쓰도록 **얇게** 만든다. `diagnose()` 의 시그니처와 반환
(`DiagnosisResult`), audit 기록, Work 생성, "이상 없음" 카드 생성은 그대로 유지한다.
**import 방향은 `diagnosis` → `workflows` 한쪽뿐이다.** `workflows` 가 `diagnosis` 를 import 하면
step 6 에서 `diagnosis` 가 `all_workflows()` 를 순회할 때 순환이 된다.

#### (b) `FRAUD_TYPES`

`claim.py` 의 `FRAUD_TYPES` 3개를 그대로 옮긴다. 값을 바꾸지 마라.

#### (c) payload builder 4개

`claim.py` 의 `_bank_a`·`_fss_relief`·`_credit_guard`·`_bank_b` 를 `PayloadContext` 를 받는
함수로 옮긴다. **산출 값은 지금과 같아야 한다** — `test_claim.py` 의 기대값이 이 step 의 테스트로 이전된다.

| 함수 | 출처 | 비고 |
|---|---|---|
| `build_relief_claim_payload(ctx)` | `claim._bank_a` | |
| `build_draft_payload(ctx)` | `claim._fss_relief` | |
| `build_block_payload(ctx)` | `claim._credit_guard` | **`address` 를 넣어라** — profile 의 `holder["address"]`. step 7 에서 명의보호가 요구할 필드다. 최소화 필터가 동의 범위 밖이면 어차피 막는다 |
| `build_suspend_payload(ctx)` | `claim._bank_b` | 중계 필드(`requester_*`·`target_account.*`)는 **넣지 마라** — 실행 중에 `relay` 가 채운다 |

`_primary_account`·`_transfer_fact` 같은 보조 함수도 함께 옮긴다.

#### (d) `WORKFLOW` 정의

```python
WORKFLOW = WorkflowDef(
    id="fraud_emergency",
    title="보이스피싱 긴급 대응",
    trigger=detect_fraud_transfer,
    steps=(
        Step(id="relief_claim", capability="file_relief_claim",
             bind=Bind.profile_institution(),
             reason="피해금이 빠져나간 송금은행이자 피해구제 신청의 법정 접수처다 (법 제3조제1항·제4조제1항)",
             payload=build_relief_claim_payload,
             deadline_spec="T1"),
        Step(id="relief_draft", capability="draft_relief_application",
             bind=Bind.any(),
             reason="피해구제 신청서(별지 제1호서식) 초안과 법정 시한을 제공한다 — 접수는 금융회사 소관이다 (법 제5·9·10조)",
             payload=build_draft_payload),
        Step(id="identity_block", capability="register_identity_theft_block",
             bind=Bind.any(), structured_only=True,
             reason="유출된 개인정보로 인한 추가 명의도용을 차단한다",
             payload=build_block_payload),
        Step(id="suspend", capability="suspend_fraud_account",
             bind=Bind.from_reply("relief_claim", "fraud_account.bank",
                                  role="은행A가 확인한 수취은행"),
             depends_on="relief_claim",
             relay=Relay(from_step="relief_claim",
                         institution_to="requester_institution",
                         fields={"receipt_number": "requester_receipt_number",
                                 "fraud_account.bank": "target_account.bank",
                                 "fraud_account.account_number": "target_account.account_number"}),
             reason="사기이용계좌를 관리하는 입금은행이다. 요청 주체는 피해자가 아니라 송금은행이므로 은행A 접수번호를 받아 요청한다 (법 제3조제4항)",
             payload=build_suspend_payload),
    ),
)
```

- `depends_on` 이 **step id** 다. 에이전트 이름은 이 파일 어디에도 없다.
- `institution_to` 가 따로 있는 이유: 요청 주체 기관명은 **레지스트리에서** 온다.
  응답에서 읽으면 에이전트가 자기 이름을 사칭할 수 있다(현 `dispatch.build_bank_b_payload` 의 설계).
- `reason` 문구는 `routing.PLAYBOOKS` 에서 그대로 옮긴다. 화면에 나가는 문구다.

### 이 step 에서 하지 않는 것

`routing.py`·`claim.py` 를 **삭제하지 마라.** `main.py` 와 `dispatch.py` 가 아직 쓰고 있다.
삭제와 배선은 step 6 이다. `discovery.py` 도 만들지 마라 — step 5 다.
이 step 이 끝난 시점에 `workflows/` 는 `diagnosis.py` 만이 부르는 상태이고, 그게 정상이다.

### 3) 테스트 — `server/tests/test_workflows.py` (신규)

- **정의 무결성**: step id 유일, `depends_on`·`relay.from_step` 이 실재, capability 4개가 전부
  `capabilities.is_known()`, 순환 없음. 일부러 깨진 `WorkflowDef` 를 만들면 `ValueError`.
- **어휘 준수**: 각 step 의 `payload(ctx)` 잎 경로가 그 capability 의 `fields_vocab` 안이다
  (`capabilities.in_vocab(...) == frozenset()`).
- **payload 값**: `test_claim.py` 의 기대값을 그대로 이전한다 — 4개 builder 의 산출이
  이전과 같은 값을 낸다(사기 유형 3종, 주계좌 선택, 금액·시각 포맷 포함).
  `build_block_payload` 에 `address` 가 추가로 들어 있다.
- **중계 필드 부재**: `build_suspend_payload(ctx)` 에 `requester_institution`·`requester_receipt_number`·
  `target_account` 가 **없다**(실행 중에 채워진다).
- **`payload_paths`**: `suspend` step 의 결과에 `requester_institution`·`requester_receipt_number`·
  `target_account.bank`·`target_account.account_number` 가 포함된다.
- **trigger**: 사기 프로필에서 카드를 만들고 `suspicious is True`; 이상거래 없는 프로필에서 `None`.
- **`format_krw`·`mask_counterparty`** 동작이 이전과 같다.
- 기존 `test_diagnosis.py` 가 **수정 없이** 통과한다(카드 구조·문구가 바뀌지 않았다는 증명).

`test_claim.py` 는 이 step 에서 삭제한다 — 검증 내용이 `test_workflows.py` 로 이전됐고,
`claim.py` 자체는 step 6 에서 삭제된다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest server/tests/test_workflows.py server/tests/test_diagnosis.py -q
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - workflow 정의에 **에이전트 이름(`bank-a` 등)이 한 번도 나오지 않는가?** (`grep -rn "bank-a\|bank-b\|fss-relief\|credit-guard" server/orchestrator/workflows/` 가 비어야 한다)
   - `workflows` → `diagnosis` import 가 없는가? (순환 방지)
   - 금융 상세 mock 데이터를 orchestrator 로 들이지 않았는가? (CLAUDE.md)
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- workflow 정의나 payload builder 에 에이전트 id 를 쓰지 마라. 이유: 이 task 전체의 목적이 그것을 없애는 것이다. `depends_on` 은 step id 다.
- `workflows` 에서 `diagnosis` 를 import 하지 마라. 이유: step 6 에서 `diagnosis` 가 `all_workflows()` 를 순회하면 순환 import 가 된다. 포맷 유틸(`format_krw` 등)도 `workflows` 쪽이 원본이 된다.
- 진단 카드의 구조·문구·값을 바꾸지 마라. 이유: `test_diagnosis.py` 와 web `DiagnosisCard` 가 읽는 계약이다. 이 step 은 위치 이동이지 재설계가 아니다.
- payload builder 산출 값을 "정리"하지 마라(`address` 추가 제외). 이유: 이전 정확성을 증명하는 대조 테스트가 깨진다.
- `build_suspend_payload` 에 중계 필드를 미리 채우지 마라. 이유: 그 값은 은행A 응답이 와야 알 수 있고, 미리 채우면 발견이 실행 중에 일어난다는 사실이 코드에서 사라진다.
- `routing.py`·`claim.py` 를 삭제하지 마라. 이유: `main.py`·`dispatch.py` 가 아직 쓰고 있다. 삭제는 step 6 이다.
- `discovery.py` 를 만들지 마라. 이유: step 5 다.
- workflow 정의를 YAML·JSON 으로 빼지 마라. 이유: `payload` 가 함수라 데이터로 표현되지 않고, 타입 안전성을 잃는다.
- `server/agents/**`·`web/**` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
