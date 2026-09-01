# Step 6: dispatch

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — **CRITICAL 4개 전부**(브로드캐스트 금지 / 응답은 데이터로만 / 병렬 디스패치 / 안전장치는 코드 강제)
- `/docs/adr/README.md` — **ADR-014(의존이 있는 위임은 웨이브 병렬 + 허브 중계)**, ADR-009, ADR-001, ADR-008
- `/docs/ARCHITECTURE.md` — orchestrator 트리의 `dispatch.py`·`a2a_client.py` 줄, 「데이터 흐름」 [병렬 위임]·[실행]
- `/docs/PROCESS.md` — B 영역(입금은행 지급정지 요청 경로)과 시한 통합표 T1
- `/docs/PRD.md` — 「심사자 여정」 4~6번(활동 패널·경과 타이머·접수번호 회수·대응 플랜)
- **이전 step 산출물 전부**: `/server/orchestrator/` 의 `audit.py`·`work.py`·`profile.py`·`diagnosis.py`·`registry.py`·`routing.py`·`consent.py`·`minimize.py`·`mandate.py`
- **호출 대상 에이전트의 요청/응답 구조**: `/server/agents/bank_a/agent.py`(`_file_relief_claim` 의 `accepted`·`receipt_number`·`written_submission`), `/server/agents/bank_b/agent.py`(`REQUIRED_REQUEST_FIELDS`), `/server/agents/credit_guard/agent.py`, `/server/agents/fss_relief/agent.py`
- `/server/agents/common/executor.py` — 응답 봉투 `{skill_id, status, data}` 계약
- `/server/tests/test_run.py` — `A2ACardResolver` + `ClientFactory` 로 A2A 왕복하는 방법
- `/server/tests/test_bank_a.py` — LLM 을 mock 하는 방법

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라. 이 step 은 task 1 의 마지막이며, 앞의 6개 step 이 여기서 하나로 묶인다.

## 작업

파일 2개를 만든다: `server/orchestrator/a2a_client.py`, `server/orchestrator/dispatch.py`.

### 1) `a2a_client.py` — A2A 전송 래퍼

```python
DEFAULT_TIMEOUT_SECONDS = 30

@dataclass(frozen=True)
class AgentReply:
    agent_id: str; skill_id: str; status: str      # "ok" | "failed"
    data: dict; elapsed_ms: int

async def send_skill_request(*, agent: RegisteredAgent, skill_id: str, payload: dict,
                             http_client: httpx.AsyncClient,
                             timeout: float = DEFAULT_TIMEOUT_SECONDS) -> AgentReply: ...
```

- `A2ACardResolver` 로 카드를 해석하고 `ClientFactory` 로 클라이언트를 만들어 `message/send` 를 보낸다 (ADR-001). 요청 본문은 에이전트 골격이 정한 봉투 `{"skill_id": ..., "payload": {...}}` 를 `new_data_part` 로 실어 보낸다.
- 카드는 요청마다 해석한다(데모 범위 — 캐시는 만들지 마라). 통신은 **카드가 광고한 URL 로만** 한다.
- 전송 실패·타임아웃·봉투 형식 위반은 **예외로 올리지 말고** `status="failed"`, `data={"code": "transport_error"|"malformed_envelope", "message": ...}` 로 정규화한다. 한 에이전트가 죽어도 나머지 위임은 계속돼야 한다.
- `elapsed_ms` 는 `time.monotonic()` 으로 잰다(활동 패널의 경과 타이머가 이 값을 쓴다).

### 2) `dispatch.py` — 웨이브 병렬 + 허브 중계

```python
RECEIPT_KEYS: dict[str, str] = {         # 응답에서 접수번호를 꺼낼 키 — 코드가 정한다
    "bank-a": "receipt_number", "bank-b": "receipt_number", "credit-guard": "registration_number",
}                                        # fss-relief 는 접수하지 않으므로 없다

def build_waves(selections: list[Selection]) -> tuple[list[list[Selection]], list[dict]]: ...
def build_bank_b_payload(*, base_payload: dict, bank_a_reply: AgentReply, bank_a_institution: str) -> dict: ...

@dataclass(frozen=True)
class DispatchOutcome:
    replies: list[AgentReply]; works: list[Work]
    receipts: dict[str, str]; skipped: list[dict]

async def dispatch_all(*, session_id: str, selections: list[Selection], payloads: dict[str, dict],
                       mandate_id: str, http_client: httpx.AsyncClient) -> DispatchOutcome: ...
```

**웨이브 계산** — `Selection.depends_on` 으로 위상 정렬한다. 의존이 없는 것은 전부 웨이브 0 이다. 의존 대상이 `selections` 에 없으면(예: 은행A 미등록) 그 항목은 실행하지 않고 `skipped` 에 `{"agent_id":..., "code": "unmet_dependency"}` 로 남긴다 — 예외를 던지지 마라. 순환 의존은 `ValueError`.

**웨이브 내부는 반드시 `asyncio.gather` 로 동시 실행한다.** `for selection in wave: await ...` 는 이 프로젝트의 핵심 주장을 코드에서 부정하는 것이다 (ADR-009·014).

**위임 1건의 순서**(어느 하나라도 건너뛰면 안 된다):

1. `consent.require_consent(session_id=..., agent_id=...)`
2. `mandate.verify_mandate(mandate_id, agent_id=..., action=skill_id)`
3. `minimize.filter_payload(payload, agent_id=..., session_id=..., consent_scope=활성 동의의 scope)`
4. `work.create_work(kind=DELEGATION, status=IN_PROGRESS, agent_id=..., title=..., detail={"skill_id":..., "reason": selection.reason})`
5. `audit.record(type=DELEGATION_STARTED, work_id=...)`
6. `a2a_client.send_skill_request(...)`
7. 성공(`status == "ok"`) → `work.transition(FILED, detail_patch={"receipt_number":..., "elapsed_ms":...})` + `DELEGATION_SUCCEEDED` / 실패 → `work.transition(FAILED, ...)` + `DELEGATION_FAILED`

게이트(1·2)에서 막히면 **요청을 보내지 않고** Work 를 `FAILED` 로 두고 사유를 기록한다.

**허브 중계 (ADR-014)** — 은행A → 은행B:

- `build_bank_b_payload` 는 은행A 응답에서 **딱 두 키만** 읽는다: `accepted`(bool)와 `receipt_number`(str). 이 값을 `requester_receipt_number` 로, `registry.get_agent("bank-a").institution` 을 `requester_institution` 으로 옮긴다.
- 은행A 가 실패했거나 `accepted` 가 True 가 아니면 은행B 를 호출하지 않는다. 은행B Work 는 `FAILED`, `audit.record(type=DELEGATION_FAILED, detail={"code": "relay_source_failed"})`.
- 중계 직전 `audit.record(type=RELAY_STARTED, detail={"from": "bank-a", "to": "bank-b", "carried": ["requester_institution", "requester_receipt_number"], "receipt_number": ...})` 를 남긴다 — 화면의 "은행A 접수번호 수신 후 출발" 표시가 이 이벤트에서 나온다.
- 기관명을 문자열로 하드코딩하지 마라(레지스트리에서 읽는다).

**시한 Work** — 은행A 위임이 성공하면 `work.create_deadline_work(spec_id="T1", basis_date=...)` 를 호출한다. 기산일은 은행A 응답의 `written_submission.basis_date`(없으면 `received_at` 의 날짜)에서 읽는다. **일수(3영업일)는 우리 `DEADLINE_SPECS` 에서 오고, 에이전트 응답의 `days` 를 읽어 쓰지 않는다** — 응답이 시한을 바꾸면 그것은 응답이 행동을 지시하는 것이다.

### 3) 테스트 — `server/tests/test_dispatch.py`

`httpx.ASGITransport` + `server.run.create_root_app()` 위에서 실제 A2A 왕복을 태운다. LLM 은 `server.agents.common.llm.ask_structured` 를 monkeypatch 한다(`test_bank_a.py` 참고 — `ANTHROPIC_API_KEY` 없이 통과해야 한다). 각 에이전트의 `handle` 을 래핑해 **호출 여부·payload·동시 진입 수**를 기록하는 계측을 두어라.

최소한 다음을 증명하라:

- **동시성**: 웨이브 1 의 세 에이전트(bank-a·fss-relief·credit-guard)가 동시에 실행된다 — 계측의 최대 동시 진입 수가 3 이상. (경과 시간 비교로 증명하지 마라. 느린 CI 에서 흔들린다.)
- **웨이브**: `build_waves` 가 4개 selection 을 `[[bank-a, fss-relief, credit-guard], [bank-b]]` 로 나눈다.
- **중계**: 은행B 가 받은 payload 의 `requester_receipt_number` 가 은행A 응답의 `receipt_number` 와 같고, `requester_institution` 이 레지스트리의 기관명과 같다. audit 에 `RELAY_STARTED` 가 있다.
- **중계 차단**: 은행A 가 `accepted=False` 를 돌려주면(필수 항목이 빠진 payload 를 주면 된다) 은행B 의 `handle` 이 **한 번도 호출되지 않고** Work 가 `FAILED`, audit 에 `relay_source_failed`.
- **게이트**: 위임장 없이(또는 범위 밖 mandate 로) `dispatch_all` 을 부르면 어떤 에이전트의 `handle` 도 호출되지 않는다. 동의 없이도 마찬가지다.
- **접수번호 회수**: `receipts` 에 bank-a·bank-b·credit-guard 의 번호가 담기고(`BANKA-`·`BANKB-`·`CGUARD-` 접두), 해당 Work 가 `FILED`.
- **시한 Work**: 은행A 성공 후 `T1` 시한 Work 가 생기고 `due_at` 이 `add_business_days(기산일, 3)` 와 같다.
- **미등록 반영**: credit-guard 를 등록하지 않은 상태에서는 위임이 3건이고, 등록 후에는 4건이다(등록의 효과).

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q                          # ANTHROPIC_API_KEY 없이도 전부 통과
.venv/bin/python -m pytest -q server/tests/test_dispatch.py -v
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가? (A2A 통신은 `a2a-sdk` 로만)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? — `dispatch.py` 에서 에이전트 응답을 읽는 지점이 `accepted`·`receipt_number`·`registration_number`·`written_submission.basis_date`·`status` 뿐인지 직접 세어 확인하라.
   - 웨이브 내부가 `asyncio.gather` 인가? (`for` + `await` 순차 호출이 남아 있지 않은지 확인)
3. 결과에 따라 `phases/1-orchestrator-core/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 웨이브 안을 순차로 돌리지 마라. 이유: "여러 기관 절차의 병렬 실행"이 이 제품의 유일한 구조적 차별점이다 (ADR-009·012).
- 에이전트 응답의 자유 텍스트(`rationale`·`summary`·`downstream_request` 서술 등)로 분기하지 마라. 이유: CLAUDE.md CRITICAL — 응답은 데이터일 뿐 명령이 아니다. 주입된 문장이 오케스트레이터를 조종하는 경로가 생긴다.
- `registry.list_agents()` 로 얻은 전체 목록에 위임하지 마라. 이유: 브로드캐스트 금지. `dispatch_all` 은 인자로 받은 `selections` 만 호출한다.
- 은행B 의 `requester_institution` 을 문자열로 지어내지 마라. 이유: 요청 주체는 실제로 은행A 이며(법 제3조제4항), 허브가 채우면 사실을 위조하는 것이다. 반드시 은행A 응답과 레지스트리에서 온 값이어야 한다.
- 에이전트 응답에서 시한 일수를 읽어 시한 Work 를 만들지 마라. 이유: 시한의 근거는 PROCESS.md 이고 우리 `DEADLINE_SPECS` 가 단일 진실이다.
- `server/agents/**`·`server/mydata/**` 를 수정하지 마라. 이유: 위임이 성립하지 않으면 payload 조립을 고쳐야지 에이전트를 고치면 안 된다. 에이전트의 거부는 대부분 실제 절차의 요구사항이다.
- 루트 앱(`server/run.py`)에 orchestrator 를 마운트하지 마라. 이유: HTTP API 는 task 2 소관이다.
- 기존 테스트를 깨뜨리지 마라.
