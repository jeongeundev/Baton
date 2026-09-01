# Step 4: registry

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — **CRITICAL: 전체 에이전트 브로드캐스트 금지 / 등록 검증은 결정론적 코드로**
- `/docs/adr/README.md` — ADR-013(등록은 화이트리스트 + Agent Card 검증), ADR-008(이기종 혼합, credit-guard 초기 미등록), ADR-011(3역할 루프), ADR-001
- `/docs/ARCHITECTURE.md` — orchestrator 트리의 `registry.py`·`routing.py` 줄, 「데이터 흐름」 [기업-등록]·[착수]
- `/docs/PRD.md` — 「심사자 여정」 1번·3번(등록의 효과가 눈에 보인다)
- `/server/agents/common/card.py` — 카드가 어떻게 만들어지는지(`supported_interfaces[0].url` 이 절대 URL)
- `/server/run.py` — 마운트 경로와 카드 URL 형식
- `/server/tests/test_run.py` — `A2ACardResolver` 로 카드를 해석하는 방법(실 HTTP 왕복 테스트)
- **이전 step 산출물**: `/server/orchestrator/db.py`(`agents` 테이블), `/server/orchestrator/audit.py`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

파일 2개를 만든다: `server/orchestrator/registry.py`, `server/orchestrator/routing.py`.

### 1) `registry.py` — 등록·검증·목록

화이트리스트는 모듈 상수다. 데모에서 인증된 기관은 이 4곳뿐이다:

```python
ALLOWED_AGENT_PATHS: dict[str, str] = {      # 마운트 경로 → 인증 기관명
    "/agents/bank-a": "은행A",
    "/agents/bank-b": "은행B",
    "/agents/fss-relief": "금융감독원",
    "/agents/credit-guard": "명의보호(금감원 개인정보 노출자 사고예방시스템 + KAIT 명의도용방지서비스)",
}
def allowed_hosts() -> frozenset[str]: ...   # BATON_BASE_URL 의 host (netloc). 환경변수는 여기서 읽는다.
```

```python
@dataclass(frozen=True)
class RegisteredAgent:
    id: str; name: str; card_url: str; rpc_url: str
    skills: list[dict]; institution: str | None; registered_at: str; registered_by: str

@dataclass(frozen=True)
class RegistrationResult:
    accepted: bool
    agent: RegisteredAgent | None = None
    reason_code: str | None = None
    reason: str | None = None

async def register_agent(*, card_url: str, registered_by: str, session_id: str,
                         http_client: httpx.AsyncClient) -> RegistrationResult: ...
async def seed_registry(*, base_url: str, http_client: httpx.AsyncClient) -> list[RegistrationResult]: ...
def list_agents() -> list[RegisteredAgent]: ...
def get_agent(agent_id: str) -> RegisteredAgent | None: ...
```

검증은 아래 순서로, **실패하면 그 자리에서 사유 코드와 함께 거부**한다. 예외를 던지지 말고 `RegistrationResult(accepted=False, ...)` 로 돌려준다(기업 콘솔이 사유를 그대로 보여준다):

| reason_code | 조건 |
|---|---|
| `unlisted_host` | URL 의 host 가 `allowed_hosts()` 에 없다 |
| `unlisted_path` | 경로가 `ALLOWED_AGENT_PATHS` 에 없다 |
| `card_unreachable` | 카드를 가져오지 못했다(연결 실패·404·타임아웃) |
| `card_invalid` | 카드에 name 이 없거나 skills 가 비어 있다 |
| `protocol_unsupported` | 프로토콜 버전이 1.0 이 아니거나 바인딩이 JSONRPC 가 아니다 |
| `url_mismatch` | 카드가 광고한 인터페이스 URL 이 등록하려는 URL 과 다른 곳을 가리킨다 |
| `duplicate` | 이미 등록된 agent_id |

- 입력 `card_url` 은 에이전트 베이스 URL(`.../agents/credit-guard`)과 카드 전체 URL(`.../.well-known/agent-card.json`) 둘 다 받아 베이스로 정규화한다. 끝 슬래시 유무도 흡수한다.
- 카드 조회는 `a2a.client.A2ACardResolver` 로 **실제 HTTP** 를 탄다 (ADR-001). 카드를 직접 파싱하는 코드를 새로 쓰지 마라.
- `agent_id` 는 경로의 마지막 세그먼트(`bank-a`·`credit-guard`)다. `rpc_url` 은 카드의 `supported_interfaces[0].url` 을 그대로 저장한다 — 레지스트리는 이 URL 만 알면 되고, 실서비스 전환은 이 값의 교체다.
- `url_mismatch` 검증이 이 step 의 보안 핵심이다: 화이트리스트 host 에 카드를 올려두고 카드 안에서는 외부 URL 을 광고하는 바꿔치기를 막는다.
- 성공은 `audit.record(type=AGENT_REGISTERED)`, 거부는 `AGENT_REGISTRATION_REJECTED`(사유 코드 포함)를 남긴다. 거부도 반드시 기록한다 — 심사자가 미인증 URL 을 넣어볼 때 그 사실이 감사 로그에 남아야 한다.
- `seed_registry` 는 **bank-a·bank-b·fss-relief 3곳만** 등록한다. **credit-guard 는 등록하지 마라** — 심사자가 기업 콘솔에서 직접 등록하는 에이전트다 (ADR-008·011). seed 도 같은 `register_agent` 경로를 타야 한다(검증을 우회하는 뒷문을 만들지 마라). `registered_by="seed"`.

### 2) `routing.py` — 선별과 이유

```python
@dataclass(frozen=True)
class RoutingRule:
    agent_id: str; skill_id: str; reason: str
    depends_on: str | None = None      # 이 에이전트의 응답이 있어야 호출할 수 있다 (ADR-014)
    structured_only: bool = False      # 규칙 기반 에이전트 — 정형 payload 만 보낸다 (ADR-008)

PLAYBOOKS: dict[str, tuple[RoutingRule, ...]] = {"fraud_emergency": (...)}
```

`fraud_emergency` 플레이북에 넣을 4개 규칙(이유 문구는 법적 근거를 포함해 화면에 그대로 노출된다):

- `bank-a` / `file_relief_claim` — "피해금이 빠져나간 송금은행이자 피해구제 신청의 법정 접수처다 (법 제3조제1항·제4조제1항)"
- `fss-relief` / `draft_relief_application` — "피해구제 신청서(별지 제1호서식) 초안과 법정 시한을 제공한다 — 접수는 금융회사 소관이다 (법 제5·9·10조)"
- `credit-guard` / `register_identity_theft_block` — "유출된 개인정보로 인한 추가 명의도용을 차단한다", `structured_only=True`
- `bank-b` / `suspend_fraud_account` — "사기이용계좌를 관리하는 입금은행이다. 요청 주체는 피해자가 아니라 송금은행이므로 은행A 접수번호를 받아 요청한다 (법 제3조제4항)", `depends_on="bank-a"`

```python
@dataclass(frozen=True)
class Selection:
    agent_id: str; skill_id: str; reason: str; depends_on: str | None
    structured_only: bool; agent: RegisteredAgent

@dataclass(frozen=True)
class RoutingResult:
    situation: str; selected: list[Selection]; skipped: list[dict]

def select_agents(*, session_id: str, situation: str = "fraud_emergency") -> RoutingResult: ...
```

- 등록된 에이전트만 선별한다. 미등록이면 `skipped` 에 `{"agent_id", "skill_id", "code": "not_registered", "reason": ...}`.
- 등록돼 있어도 **카드에 그 skill_id 가 선언돼 있지 않으면** 선별하지 않는다(`code: "skill_not_declared"`). 카드가 광고하지 않은 능력을 허브가 가정하면 안 된다.
- `audit.record(type=ROUTED)` 에 선별 목록(에이전트·스킬·이유)과 제외 목록(사유)을 함께 남긴다 — CLAUDE.md 가 요구하는 "선별 이유 기록"이다.
- **`list_agents()` 결과를 그대로 위임 대상으로 돌려주는 함수를 만들지 마라.** 위임 대상은 `select_agents` 의 `selected` 뿐이다(브로드캐스트 금지).

### 3) 테스트 — `server/tests/test_registry.py`, `server/tests/test_routing.py`

`httpx.ASGITransport` + `server.run.create_root_app()` 으로 실제 카드 해석을 태운다. 최소한 다음을 증명하라:

**registry**
- 정상 등록(`/agents/credit-guard`) → `agents` 테이블 저장 + audit `AGENT_REGISTERED`, `rpc_url` 이 카드의 인터페이스 URL 과 같다.
- 카드 전체 URL(`.../.well-known/agent-card.json`)과 끝 슬래시가 붙은 URL 도 같은 결과가 된다.
- `http://evil.example/agents/bank-a` → `unlisted_host` 거부 + audit `AGENT_REGISTRATION_REJECTED`.
- 화이트리스트에 없는 경로 → `unlisted_path`.
- 존재하지 않는 경로의 카드 → `card_unreachable`.
- **`url_mismatch`**: 다른 base_url 로 만든 카드를 화이트리스트 경로에 마운트한 테스트용 앱을 조립해 거부되는지 확인한다(`create_agent_app` + `build_agent_card(base_url="http://evil.example")` 조합, `server/tests/dummy_agent.py` 참고).
- 같은 URL 을 두 번 등록 → `duplicate`.
- `seed_registry` 후 `list_agents()` 가 3개이고 `credit-guard` 가 없다.

**routing**
- seed 상태에서 `selected` 가 3개(bank-a·fss-relief·bank-b)이고 `skipped` 에 credit-guard(`not_registered`)가 있다.
- credit-guard 등록 후 `selected` 가 4개이고 credit-guard 의 `structured_only` 가 True 다.
- `bank-b` selection 의 `depends_on == "bank-a"`.
- audit `ROUTED` 의 detail 에 선별 이유와 제외 사유가 모두 있다.
- 카드에 없는 스킬을 요구하도록 `PLAYBOOKS` 를 임시 교체하면 `skill_not_declared` 로 빠진다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가? (카드 해석은 `a2a-sdk` — 자체 파서 금지)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? (브로드캐스트 경로 부재, 등록 검증이 코드로 강제됨)
3. 결과에 따라 `phases/1-orchestrator-core/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `seed_registry` 에서 credit-guard 를 등록하지 마라. 이유: 심사자가 직접 등록해 "등록의 효과"를 눈으로 보는 것이 MVP 루프의 첫 단계다 (ADR-008·011).
- 검증을 건너뛰는 등록 경로(테스트 편의용 `force=True` 등)를 만들지 마라. 이유: ADR-013 의 주장이 코드에서 무력화된다.
- 등록 전체 목록을 위임 대상으로 돌려주는 함수를 만들지 마라. 이유: CLAUDE.md CRITICAL — 브로드캐스트 금지.
- 카드 JSON 을 직접 파싱하는 코드를 쓰지 마라. 이유: `a2a-sdk` 의 타입을 쓰는 것이 ADR-001 의 이행이고, 필드명이 SDK 버전에 묶여 있다(카드 URL 은 `supported_interfaces[0].url` 이다).
- 라우팅 판단을 LLM 에 맡기지 마라. 이유: 선별은 결정론적 플레이북이며 이유가 감사 로그로 증명돼야 한다.
- `server/agents/**`·`server/mydata/**`·`server/run.py` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
