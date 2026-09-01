# Step 1: agent-policy

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — 비협상 규칙 (특히 "금융 상세 mock 데이터는 `server/agents/*` 안에만")
- `/docs/AGENT_NETWORK_DESIGN.md` — **§0 표(정책 선언 행), §1「정책 확장」이 이 step 의 설계 근거다**
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/adr/008-heterogeneous-agents.md` — 규칙 기반 에이전트도 표준만 지키면 붙는다
- `/server/agents/common/card.py` — 지금의 카드 빌더
- `/server/agents/bank_a/agent.py` — `REQUIRED_CLAIM_FIELDS`, `SKILLS`, 응답의 `fraud_account`
- `/server/agents/bank_b/agent.py` — `REQUIRED_REQUEST_FIELDS`, `FORM_FIELDS`, `SKILLS`
- `/server/agents/fss_relief/agent.py` — `REQUIRED_APPLICATION_FIELDS`, `SKILLS`(스킬 2개)
- `/server/agents/credit_guard/agent.py` — `REQUIRED_FIELDS`, `SKILLS`
- `/server/orchestrator/minimize.py` — `AGENT_FIELD_SCOPES` (정책 `requires` 의 값 출처)
- `/server/tests/dummy_agent.py` — 테스트용 더미 에이전트도 카드 빌더를 쓴다
- **이전 step 산출물**: `/server/orchestrator/capabilities.py` — `fields_vocab` 이 정책 검증의 기준이다

## 배경

지금은 "어느 기관에 어떤 필드를 넘겨도 되는가"를 **허브가** `minimize.AGENT_FIELD_SCOPES` 에 적어 두고 있다.
기관이 자기 정책을 말할 방법이 없다.

A2A 표준에는 `AgentExtension{uri, description, required, params}` 라는 **data-only 확장** 메커니즘이 있다.
URI 와 `params` 스키마는 우리가 정한다. 이 step 은 4개 에이전트가 자기 Agent Card 에
`requires / optional / shares` 를 실어 광고하게 만든다.

**허브는 이 step 에서 아직 정책을 읽지 않는다.** 읽는 쪽은 step 2 다.

## 작업

### 1) `server/agents/common/policy.py` (신규)

```python
POLICY_EXTENSION_URI = "https://baton.dev/ext/data-policy/v1"
POLICY_EXTENSION_DESCRIPTION = "Baton 데이터 정책 — 스킬별 필수·선택 필드와 재공유 허용 범위"

def policy_extension(
    *,
    skills: dict[str, dict],          # {capability_id: {"requires": [...], "optional": [...], "purpose": "..."}}
    shares: dict[str, dict] | None = None,  # {필드 경로: {"to": ["*"] | [capability_id, ...], "reason": "..."}}
) -> AgentExtension: ...
```

- `params` 는 `google.protobuf.struct_pb2.Struct` 다. **dict 를 직접 대입할 수 없다.**
  `google.protobuf.json_format.ParseDict(payload_dict, extension.params)` 로 채운다.
  자체 직렬화 함수를 만들지 마라.
- `required=False` 로 고정한다. A2A 스펙상 data-only 확장은 `required` 로 표시하지 않는다.
  이 확장을 필수로 만드는 것은 **Baton 등록 심사**의 일이며 step 2 에서 한다.
- `shares` 의 `to` 는 `"*"`(누구에게나) 또는 **capability id 목록**이다.
  기관 유형 어휘(`"bank"` 같은 것)를 새로 만들지 마라 — 이미 있는 capability 어휘로 충분하고,
  새 어휘를 만들면 그 값을 검증할 방법이 없다.
- `reason` 은 감사 로그와 화면에 그대로 나가는 한국어 설명 문자열이다.

### 2) `server/agents/common/card.py` (수정)

```python
def build_agent_card(
    *, name: str, description: str, base_url: str, mount_path: str,
    skills: list[AgentSkill],
    extensions: list[AgentExtension] | None = None,
    version: str = "1.0.0",
) -> AgentCard: ...
```

- 확장은 `AgentCapabilities(streaming=False, push_notifications=False, extensions=extensions or [])`
  에 싣는다. `AgentCard` 최상위가 아니라 `capabilities` 안이다.
- `extensions` 는 **선택 인자**로 둔다(기본값 `None`). `server/tests/dummy_agent.py` 는 정책 없이도
  카드를 만들 수 있어야 한다 — step 2 에서 "정책 없는 카드는 등록 거부"를 반증하는 데 쓴다.
- `provider` 필드는 추가하지 마라. 쓰는 곳이 없다.

### 3) 에이전트 4개의 정책 선언

각 `agent.py` 에 `POLICY = policy_extension(...)` 을 두고 `create_app()` 의 `build_agent_card(...)` 에
`extensions=[POLICY]` 로 넘긴다. `REQUIRED_*` 기존 상수는 **삭제하지 말고** 그대로 둔다 —
핸들러의 검증 로직이 계속 쓰고, 정책의 `requires` 와 값이 같은지는 테스트가 대조한다.

**`requires` 는 "없으면 거절하는 필드"가 아니라 "이 스킬을 수행하는 데 필요한 필드"다.**
허브의 최소화 필터가 `requires` 를 통과 조건으로 쓰므로, 여기 없는 필드는 그 기관에 영영 도달하지 않는다.
그래서 `bank-a` 의 `damage_transfer.*` 처럼 "없어도 접수는 되지만 있어야 제 일을 하는" 필드도 `requires` 에 넣는다.

#### bank-a (`server/agents/bank_a/agent.py`)

```python
skills = {
  "file_relief_claim": {
    "requires": ["victim_name", "victim_birth_date", "victim_contact", "victim_address",
                 "damage_detail", "claim_reason",
                 "damage_transfer.occurred_at", "damage_transfer.amount_krw"],
    "optional": [],
    "purpose": "전화·구술 피해구제 신청 접수 (법 제3조제1항, 시행령 제3조제2항 전단)",
  }
}
shares = {
  "receipt_number": {"to": ["*"],
      "reason": "접수 사실은 피해자와 관계 기관 어디에나 제시할 수 있다"},
  "fraud_account.bank": {"to": ["suspend_fraud_account"],
      "reason": "지급정지를 요청할 입금은행을 특정하기 위해서만 넘긴다 (법 제3조제4항)"},
  "fraud_account.account_number": {"to": ["suspend_fraud_account"],
      "reason": "지급정지 대상 계좌를 특정하기 위해서만 넘긴다 — 그 밖의 목적으로는 제공하지 않는다"},
}
```

`check_suspicious_transfer` 는 capability 어휘에 없는 스킬이므로 **정책 선언에 넣지 마라.**

#### bank-b (`server/agents/bank_b/agent.py`)

```python
skills = {
  "suspend_fraud_account": {
    "requires": ["requester_institution", "requester_receipt_number",
                 "target_account.bank", "target_account.account_number", "request_reason",
                 "victim.name", "victim.birth_date", "victim.contact",
                 "officer.name", "officer.position", "officer.contact",
                 "deposit.occurred_at", "deposit.amount_krw"],
    "optional": [],
    "purpose": "송금은행의 지급정지 요청 접수 (법 제3조제4항·제4조제1항, 별지 제2호서식)",
  }
}
shares = {"receipt_number": {"to": ["*"], "reason": "지급정지 접수 사실은 요청 주체와 피해자에게 제시할 수 있다"}}
```

#### fss-relief (`server/agents/fss_relief/agent.py`)

```python
skills = {
  "draft_relief_application": {
    "requires": [ ... minimize.AGENT_FIELD_SCOPES["fss-relief"] 의 24개 경로 전부 ... ],
    "optional": [],
    "purpose": "피해구제 신청서(별지 제1호서식) 초안 작성 — 접수는 금융회사 소관이다 (법 제5·9·10조)",
  }
}
shares = {}
```

`explain_deadlines` 는 capability 어휘에 없으므로 정책 선언에 넣지 마라.

#### credit-guard (`server/agents/credit_guard/agent.py`)

```python
skills = {
  "register_identity_theft_block": {
    "requires": ["name", "resident_registration_number", "mobile_phone", "phone"],
    "optional": ["address"],
    "purpose": "명의도용 차단 등록 (금감원 개인정보 노출자 사고예방시스템 + KAIT M-Safer)",
  }
}
shares = {"registration_number": {"to": ["*"], "reason": "차단 등록 사실은 본인과 관계 기관에 제시할 수 있다"}}
```

**`optional: ["address"]` 는 선언만 하고, `handle()` 은 이 step 에서 바꾸지 마라.**
명의보호가 실제로 주소를 요구하는 것(`INPUT_REQUIRED`)은 step 7 이다.
지금 켜면 `test_journey`·`test_dispatch` 가 이 step 부터 빨간 상태가 되어 이후 6개 step 이 그 위에서 굴러간다.

### 4) 테스트 — `server/tests/test_agent_policy.py` (신규)

- 4개 에이전트의 `create_app(base_url=...)` 으로 만든 카드에서
  `a2a.extensions.common.find_extension_by_uri(card, POLICY_EXTENSION_URI)` 가 확장을 찾는다.
- `MessageToDict(extension.params)` 로 읽은 `skills` 의 모든 키가 `capabilities.is_known()` 이다.
- 모든 `requires ∪ optional` 이 `capabilities.in_vocab(cap, fields) == frozenset()` 을 만족한다(어휘 안).
- `requires ∩ optional == ∅`.
- 정책의 `requires` 와 각 에이전트의 기존 상수가 어긋나지 않는다:
  - `bank-a`: `set(REQUIRED_CLAIM_FIELDS) ⊆ set(requires)`
  - `bank-b`: `set(REQUIRED_REQUEST_FIELDS) ⊆ {경로의 첫 세그먼트} ∪ set(requires)`
  - `credit-guard`: `{r["field"] for r in REQUIRED_FIELDS} == set(requires)`
- `bank-a` 의 `shares["fraud_account.account_number"]["to"] == ["suspend_fraud_account"]` 이고
  `"*"` 가 아니다.
- `shares` 의 모든 `to` 원소가 `"*"` 이거나 `capabilities.is_known()` 이다.
- `extensions` 를 주지 않은 `build_agent_card(...)`(더미 에이전트) 의 카드에는 확장이 없다.
- `explain_deadlines`·`check_suspicious_transfer` 가 정책 `skills` 에 없다.

기존 `test_card.py`·`test_run.py`·`test_bank_a.py`·`test_bank_b.py`·`test_fss_relief.py`·
`test_credit_guard.py`·`test_journey.py` 가 모두 그대로 통과해야 한다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest server/tests/test_agent_policy.py -q
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ADR 기술 스택을 벗어나지 않았는가? (확장은 `a2a.types.AgentExtension` — 자체 필드 추가 금지)
   - `params` 를 protobuf `Struct` 로 다뤘는가? (자체 직렬화 금지)
   - CLAUDE.md 비협상 규칙: 금융 상세 mock 데이터가 `server/agents/*` 밖으로 나가지 않았는가?
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `credit_guard` 의 `handle()` 을 바꿔 주소를 요구하게 만들지 마라. 이유: step 7 의 일이고, 지금 켜면 이후 6개 step 이 깨진 테스트 위에서 진행된다.
- `REQUIRED_CLAIM_FIELDS` 등 에이전트의 기존 검증 상수를 삭제하지 마라. 이유: 핸들러가 쓰고 있고, 정책과의 대조 테스트가 그 값을 근거로 삼는다.
- `server/orchestrator/**` 를 수정하지 마라. 이유: 허브가 정책을 읽는 것은 step 2 다.
- `AgentExtension.required` 를 `True` 로 두지 마라. 이유: A2A 스펙상 data-only 확장은 required 로 표시하지 않는다. 필수화는 레지스트리 심사의 몫이다.
- `to` 에 `"bank"` 같은 새 기관 유형 어휘를 만들지 마라. 이유: 검증할 근거가 없는 어휘가 생긴다. capability id 를 쓴다.
- 카드 JSON 을 직접 조립하지 마라. 이유: ADR-001 — 카드는 `a2a-sdk` 타입으로만 만든다.
- 기존 테스트를 깨뜨리지 마라.
