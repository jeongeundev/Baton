# Step 0: capabilities

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — 비협상 규칙
- `/docs/AGENT_NETWORK_DESIGN.md` — **§1「Capability 어휘」가 이 step 의 설계 근거다**
- `/docs/adr/015-agent-delegation-network.md` — capability 어휘를 Baton 이 정하는 이유
- `/docs/PROCESS.md` — 법정 서식과 각 절차의 주체
- `/server/orchestrator/minimize.py` — **`AGENT_FIELD_SCOPES` 상수. 이 step 의 `fields_vocab` 은 이 값에서 온다**
- `/server/orchestrator/dispatch.py` — **`RECEIPT_KEYS`·`RESULT_TYPES` 상수 (파일 상단). 이 step 의 `receipt_key`·`result_type` 은 이 값에서 온다**

## 배경

지금 허브는 "어느 **에이전트**에게 어떤 필드가 나가는가"를 `minimize.AGENT_FIELD_SCOPES` 에,
"어느 **에이전트**의 응답에서 접수번호를 어떤 키로 꺼내는가"를 `dispatch.RECEIPT_KEYS` 에 적어 두고 있다.
둘 다 `agent_id` 가 키다. 그래서 새 기관이 등록해도 이 표에 이름이 없으면 아무 일도 못 한다.

이 step 은 그 축을 **capability(= Baton 이 공개 규격으로 정한 skill id)** 로 옮기기 위한 어휘 파일을 만든다.
마이데이터가 은행마다 다른 API 를 허용하지 않고 표준 API 를 구현하게 하는 것과 같은 모델이다.

## 작업

파일 1개를 만든다: `server/orchestrator/capabilities.py`.

### 시그니처

```python
@dataclass(frozen=True)
class Capability:
    id: str
    name: str                      # 동의 카드·활동 패널에 그대로 나가는 이름
    fields_vocab: frozenset[str]   # 이 capability 의 payload 에 올 수 있는 잎 경로 전체
    receipt_key: str | None        # 응답 봉투에서 접수번호를 꺼낼 키. None 이면 접수기관이 아니다
    result_type: str               # "filing" | "draft_received" | "registration"


class UnknownCapability(Exception):
    """capability 어휘에 없는 id. code: unknown_capability"""


CAPABILITIES: dict[str, Capability] = {...}

def get(capability_id: str) -> Capability: ...      # 없으면 UnknownCapability
def is_known(capability_id: str) -> bool: ...
def in_vocab(capability_id: str, fields: Iterable[str]) -> frozenset[str]: ...
    # 어휘를 벗어난 필드만 돌려준다. 비어 있으면 전부 어휘 안이다.
```

### 등록할 capability 4개

값은 **지금 코드에서 그대로 옮긴다**. 새로 지어내는 값은 `register_identity_theft_block` 의
`address` 하나뿐이다(step 7 에서 명의보호가 `optional` 로 요구할 필드다).

| id | name | receipt_key | result_type | fields_vocab 출처 |
|---|---|---|---|---|
| `file_relief_claim` | 피해구제 신청 접수 | `receipt_number` | `filing` | `AGENT_FIELD_SCOPES["bank-a"]` 그대로 |
| `suspend_fraud_account` | 사기계좌 지급정지 요청 | `receipt_number` | `filing` | `AGENT_FIELD_SCOPES["bank-b"]` 그대로 |
| `draft_relief_application` | 피해구제 신청 초안 작성 | `None` | `draft_received` | `AGENT_FIELD_SCOPES["fss-relief"]` 그대로 |
| `register_identity_theft_block` | 명의도용 차단 등록 | `registration_number` | `registration` | `AGENT_FIELD_SCOPES["credit-guard"]` **+ `address`** |

- `fields_vocab` 은 잎 경로를 전부 열거한다. `victim.*` 같은 와일드카드를 만들지 마라 —
  `minimize.py` 가 와일드카드를 두지 않는 이유(새 하위 필드의 기본값이 "차단"이어야 한다)와 같다.
- `name` 은 화면에 나가는 한국어 이름이다. 위 표의 문구를 그대로 쓴다.

### 이 step 에서 하지 않는 것

**`minimize.py`·`dispatch.py` 를 수정하지 마라.** 두 파일의 상수는 step 6 에서 삭제한다.
이 step 이 끝난 시점에 `capabilities.py` 는 **아무도 호출하지 않는 신규 모듈**이고, 그게 정상이다.
배선을 앞당기려 하면 `routing`·`dispatch` 가 반쯤 부서진 채로 다음 step 에 넘어간다.

### 테스트 — `server/tests/test_capabilities.py`

이 step 의 테스트는 **"값이 정확히 이전됐다"를 증명하는 대조 테스트**다. step 6 에서 원본 상수를
삭제할 때 그 삭제가 안전했는지를 이 테스트가 보증한다. 반드시 원본 모듈을 import 해서 비교하라.

- `CAPABILITIES` 의 모든 항목에서 `key == value.id` 다.
- `file_relief_claim.fields_vocab == minimize.AGENT_FIELD_SCOPES["bank-a"]`
- `suspend_fraud_account.fields_vocab == minimize.AGENT_FIELD_SCOPES["bank-b"]`
- `draft_relief_application.fields_vocab == minimize.AGENT_FIELD_SCOPES["fss-relief"]`
- `register_identity_theft_block.fields_vocab == minimize.AGENT_FIELD_SCOPES["credit-guard"] | {"address"}`
- `receipt_key` 4개가 `dispatch.RECEIPT_KEYS` 의 대응 값과 같고, `draft_relief_application.receipt_key is None`
  이며 `dispatch.RECEIPT_KEYS` 에 `"fss-relief"` 키가 없다.
- `result_type` 4개가 `dispatch.RESULT_TYPES` 의 대응 값과 같다.
- `get("없는-id")` → `UnknownCapability`
- `in_vocab("file_relief_claim", ["victim_name", "secret"])` → `{"secret"}`
- 모든 `fields_vocab` 원소가 문자열이고 빈 문자열이 아니며, 공백을 포함하지 않는다.

**이 대조 테스트는 수명이 정해져 있다.** step 6 에서 원본 상수(`AGENT_FIELD_SCOPES`·`RECEIPT_KEYS`·
`RESULT_TYPES`)가 삭제되면 이 테스트도 그때 "명시적 기대값 고정" 테스트로 바뀐다. 그 전환을 쉽게
하려면 대조 테스트와 그 밖의 테스트(`get`·`in_vocab`·형식 검사)를 **별도 함수로 분리해** 두어라.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest server/tests/test_capabilities.py -q
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가? (`server/orchestrator/` 안의 새 모듈)
   - ADR 기술 스택을 벗어나지 않았는가? (표준 라이브러리만. 새 의존성 금지)
   - CLAUDE.md 비협상 규칙을 위반하지 않았는가? (금융 상세 mock 데이터를 orchestrator 로 들이지 않았는가)
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `minimize.py`·`dispatch.py`·`routing.py`·`main.py` 를 수정하지 마라. 이유: 배선은 step 6 의 일이고, 지금 손대면 아직 없는 `discovery`·`workflows` 를 전제한 반쪽 코드가 남는다.
- `fields_vocab` 값을 "정리"하거나 새 필드를 추가하지 마라(`address` 제외). 이유: 대조 테스트가 깨지고, step 6 에서 원본 상수를 삭제할 근거가 사라진다.
- 와일드카드 경로(`victim.*`)를 도입하지 마라. 이유: 서식에 없던 하위 필드가 payload 에 끼어들었을 때 기본값이 "통과"가 되어 최소화가 무력해진다.
- capability 목록을 YAML·JSON 데이터 파일로 빼지 마라. 이유: 타입 안전성을 잃는다 (설계 문서 §4 의 명시적 선택).
- `server/agents/**`·`server/mydata/**`·`web/**` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
