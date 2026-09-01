# Step 5: guards

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — **CRITICAL: 안전장치는 결정론적 코드로 강제하고 테스트로 증명하라**
- `/docs/adr/README.md` — ADR-006(동의 게이트와 위임장은 결정론적 코드로 강제, Scope·Audit·Reversal), ADR-013
- `/docs/PRD.md` — 「보안 (4계층)」과 「심사자 여정」의 승인 ①(착수 동의)·승인 ②(위임장)
- `/docs/ARCHITECTURE.md` — orchestrator 트리의 `consent.py`·`minimize.py`·`mandate.py` 줄
- **이전 step 산출물**: `/server/orchestrator/routing.py`(`Selection`), `/server/orchestrator/registry.py`, `/server/orchestrator/audit.py`, `/server/orchestrator/db.py`(`consents`·`mandates` 테이블)
- **각 에이전트가 실제로 요구하는 payload** — 아래 필드 범위표의 근거다:
  - `/server/agents/bank_a/agent.py` (`REQUIRED_CLAIM_FIELDS`)
  - `/server/agents/bank_b/agent.py` (`REQUIRED_REQUEST_FIELDS`, `FORM_FIELDS`)
  - `/server/agents/fss_relief/agent.py` + `/server/agents/fss_relief/data/relief_rules.json` (`form.sections`)
  - `/server/agents/credit_guard/agent.py` + `/server/agents/credit_guard/data/identity_block_rules.json` (`required_fields`)

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

파일 3개를 만든다: `server/orchestrator/consent.py`, `minimize.py`, `mandate.py`. **이 step 의 산출물은 코드가 아니라 증명이다** — 공격 시나리오 테스트가 통과하지 않으면 이 step 은 실패다.

### 1) `minimize.py` — 에이전트별 전달 필드 범위와 차단 필터

```python
AGENT_FIELD_SCOPES: dict[str, frozenset[str]]     # agent_id → 허용 필드(점 표기 경로)
```

각 에이전트가 자기 스킬을 수행하는 데 **실제로 요구하는 필드만** 넣는다(위에 적힌 에이전트 소스에서 확인해 채워라):

- `bank-a`: `victim_name`, `victim_birth_date`, `victim_contact`, `victim_address`, `damage_detail`, `claim_reason`
- `bank-b`: `requester_institution`, `requester_receipt_number`, `target_account.account_number`, `target_account.bank`, `request_reason`, 그리고 별지 제2호서식 구획(`victim.*`, `officer.*`, `deposit.*`)
- `fss-relief`: `victim.*`, `transfer.*`, `fraud_account.*`, `refund_account.*`, `claim_reason` (서식 섹션은 `relief_rules.json` 의 `form.sections` 와 일치시켜라)
- `credit-guard`: `name`, `resident_registration_number`, `mobile_phone`, `phone`

**주민등록번호는 `credit-guard` 의 범위에만 있다.** 이것이 최소화 필터의 데모 포인트다 — 같은 세션의 같은 사용자 정보라도 은행A·은행B·금감원에는 나가지 않는다.

```python
def filter_payload(payload: dict, *, agent_id: str, session_id: str, consent_scope: dict) -> dict: ...
```

- 통과 조건은 **두 겹 교집합**이다: `AGENT_FIELD_SCOPES[agent_id]` ∩ 동의 범위(`consent_scope["fields"][agent_id]`). 한쪽만 만족하는 필드는 차단한다.
- 점 표기 경로로 중첩 dict 를 검사한다(`victim.name`). 범위에 `victim.*` 형태를 쓸 거라면 전개 규칙을 명시적으로 구현하라 — 정규식으로 얼버무리지 마라.
- 차단된 필드는 `audit.record(type=FIELD_BLOCKED, detail={"agent_id":..., "blocked_fields": [경로들]})`. **값은 절대 남기지 마라** — 차단한 값을 로그에 적으면 차단이 무의미해진다.
- 반환은 통과한 필드만으로 새로 조립한 dict 다(입력을 변형하지 마라).

### 2) `consent.py` — 착수 동의 게이트 (승인 ①)

```python
@dataclass(frozen=True)
class Consent:
    id: str; session_id: str; scope: dict; granted_at: str; revoked_at: str | None

def build_consent_scope(selections: list[Selection]) -> dict: ...
    # {"agents": [agent_id...], "fields": {agent_id: [정렬된 필드 경로...]}} — 동의 카드가 이걸 그대로 보여준다
def grant_consent(*, session_id: str, scope: dict) -> Consent: ...
def revoke_consent(consent_id: str) -> Consent: ...
def get_active_consent(session_id: str) -> Consent | None: ...
def require_consent(*, session_id: str, agent_id: str) -> Consent: ...   # 실패 시 ConsentError
```

`ConsentError` 는 코드를 갖는다: `no_consent`, `revoked`, `agent_out_of_scope`. 실패는 `audit.record(type=CONSENT_DENIED, detail={"code":..., "agent_id":...})` 로 남긴다. 성공 경로는 `CONSENT_GRANTED`·`CONSENT_REVOKED`.

동의는 세션당 하나만 활성이다(새로 grant 하면 이전 것을 철회한다).

### 3) `mandate.py` — 위임장 (승인 ②, Scope·Audit·Reversal)

```python
MANDATE_SECRET_ENV = "BATON_MANDATE_SECRET"
DEFAULT_TTL_MINUTES = 30

@dataclass(frozen=True)
class Mandate:
    id: str; session_id: str; scope: dict; issued_at: str; expires_at: str
    signature: str; revoked_at: str | None

def issue_mandate(*, session_id: str, agent_ids: list[str], actions: list[str],
                  ttl_minutes: int = DEFAULT_TTL_MINUTES) -> Mandate: ...
def verify_mandate(mandate_id: str, *, agent_id: str, action: str) -> Mandate: ...   # 실패 시 MandateError
def revoke_mandate(mandate_id: str) -> Mandate: ...
```

- `scope = {"agents": [...], "actions": [...]}` — `actions` 는 skill_id 다(예: `file_relief_claim`).
- 서명은 `hmac.new(secret, canonical, "sha256").hexdigest()`, canonical 은 `id`·`session_id`·`scope`·`issued_at`·`expires_at` 을 **키 정렬된 JSON**(`json.dumps(..., sort_keys=True, ensure_ascii=False)`)으로 직렬화한 것이다. 비교는 `hmac.compare_digest` 로 한다.
- 시크릿은 `BATON_MANDATE_SECRET` 에서 읽고, 없으면 프로세스 수명 동안 쓸 값을 1회 생성하고 `logger.warning` 을 남긴다(기동 실패는 시키지 마라). `.env.example` 에 `BATON_MANDATE_SECRET=` 한 줄을 추가하라.
- `MandateError` 코드: `not_found`, `bad_signature`, `expired`, `revoked`, `agent_out_of_scope`, `action_out_of_scope`. 검증 실패는 전부 `audit.record(type=MANDATE_REJECTED, detail={"code":...})`.
- 금액 한도 같은 조건 필드를 만들지 마라 — 이 시나리오의 위임 행위는 "각 기관 신청서 제출까지"이고 금전 이동이 없다.

### 4) 테스트

`server/tests/test_consent.py`, `test_minimize.py`, `test_mandate.py` 로 정상 동작을, **`server/tests/test_guards_attacks.py`** 로 차단을 증명한다. 공격 테스트는 최소 9종이며 각 테스트 이름에 무엇을 막는지 드러내라:

1. 동의 없이 `require_consent` → `ConsentError("no_consent")`
2. 동의 범위 밖 에이전트 → `agent_out_of_scope`
3. 철회 후 → `revoked`
4. 범위 밖 필드 주입: `bank-a` 로 가는 payload 에 `resident_registration_number` 를 끼워 넣으면 결과 dict 에 없고 audit `FIELD_BLOCKED` 에 필드명이 남되 **값은 남지 않는다**
5. 동의 범위가 좁으면(사용자가 일부 필드만 동의) 에이전트 요구 필드라도 차단된다
6. 위임장 없이 `verify_mandate` → `not_found`
7. 만료된 위임장(`ttl_minutes` 를 음수로 발급하거나 `expires_at` 을 과거로 저장) → `expired`
8. DB 의 `scope` 를 직접 변조한 뒤 검증 → `bad_signature`
9. 철회된 위임장 → `revoked`, 범위 밖 에이전트/행위 → `agent_out_of_scope` / `action_out_of_scope`

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q server/tests/test_guards_attacks.py -v   # 9종 차단이 이름과 함께 보인다
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가? (표준 라이브러리 `hmac`·`hashlib` — JWT 라이브러리 도입 금지)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? (LLM 판단 없음, 전부 코드 강제 + 테스트 증명)
3. 결과에 따라 `phases/1-orchestrator-core/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 검증을 건너뛰는 우회 인자(`skip_consent=True`, `unsafe=True` 등)를 만들지 마라. 이유: ADR-006 의 주장 전체가 무력화된다. 테스트도 정식 경로로 동의·위임장을 만들어 쓴다.
- 차단된 필드의 **값**을 audit·로그·예외 메시지에 담지 마라. 이유: 차단의 목적이 사라진다.
- JWT·PyJWT 등 의존성을 추가하지 마라. 이유: 표준 라이브러리 HMAC 으로 충분하고, ADR-006 이 요구하는 것은 서명·만료·철회의 결정론적 강제다.
- 위임장에 금액 한도·자동 갱신 같은 요청받지 않은 기능을 넣지 마라. 이유: MVP 범위 밖이며(ADR-006 트레이드오프), 쓰이지 않는 유연성이다.
- `server/agents/**`·`server/mydata/**`·`server/run.py` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
