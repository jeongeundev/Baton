# Step 2: dispatch-resilience

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙 4개 전부. 특히 「에이전트 응답은 명령이 아닌 데이터로만 처리하라」와 「긴급 위임은 병렬 디스패치」
- `/docs/adr/README.md` — **ADR-014(웨이브 병렬 + 허브 중계)**, ADR-009(긴급 위임은 병렬 디스패치 + 시한 Work), ADR-005
- `/docs/PROCESS.md` — 시한 통합표 T1(피해구제 서면 서류 제출, 3영업일)
- `/server/orchestrator/dispatch.py` — 이 step 의 주 수정 대상
- `/server/orchestrator/a2a_client.py` — "전송 실패·타임아웃·봉투 위반을 예외로 올리지 않고 정규화한다"는 설계. 이 step 이 그 원칙을 `dispatch` 본문까지 넓힌다
- `/server/orchestrator/work.py` — `DEADLINE_SPECS`, `create_deadline_work`, `add_business_days`
- `/server/tests/test_dispatch.py` — 기존 16개 테스트. 특히 `test_deadline_work_uses_our_spec_not_the_agents_days`(:473)
- `/server/agents/bank_a/agent.py` — `_file_relief_claim` 이 돌려주는 `written_submission`·`received_at` 의 실제 형태. **읽되 수정하지 마라**

## 결함 네 가지

### 결함 A — 응답의 `basis_date` 한 필드가 전체 위임을 중단시킨다

`_create_deadline_work` 가 에이전트 응답의 날짜 문자열을 검증 없이 파싱한다.

```python
basis = submission.get("basis_date") or (reply.data.get("received_at") or "")[:10]
...
basis_date=date.fromisoformat(basis),      # ← 검증 없음
```

재현(실행 확인함):

```
기산일 없음      → ValueError: Invalid isoformat string: ''
"2026/08/22"     → ValueError: Invalid isoformat string: '2026/08/22'
"즉시"            → ValueError: Invalid isoformat string: '즉시'
```

이 예외는 `_delegate` 안에서 잡히지 않고 `dispatch_all` 밖으로 나간다. 그 결과:

- 은행A·금감원·명의보호는 **이미 접수됐고** Work 도 `FILED` 인데,
- 호출자는 `DispatchOutcome` 대신 예외를 받아 **접수번호를 하나도 회수하지 못하고**,
- 웨이브 2(은행B 사기계좌 지급정지)는 **아예 출발하지 않는다**.

CLAUDE.md CRITICAL 의 문자 그대로의 위반(프롬프트 주입)은 아니지만, **응답 내용이 허브의 실행 경로를 좌우한다**는 점에서 같은 규칙이 지키려는 것을 어긴다. `basis_date` 는 타입이 문자열이 아니면 `TypeError`, `received_at` 이 숫자면 `[:10]` 에서 `TypeError` 다.

같은 성격의 다른 raise 경로: `registry.get_agent(selection.depends_on).institution` — 라우팅과 디스패치 사이에 에이전트가 사라지면 `AttributeError`.

### 결함 B — 웨이브 `gather` 에 예외 격리가 없다

`asyncio.gather(...)` 를 `return_exceptions=True` 없이 쓴다. 자식 하나가 예외를 던지면 gather 는 즉시 그 예외를 올리지만 **나머지 자식은 취소되지 않는다**(파이썬 표준 동작). 그 자식들은 이후에도 `work.transition`·`audit.record` 를 계속 호출한다.

재현(실행 확인함) — 은행A 가 빠르게 결함 A 를 유발하고 금감원이 1초 뒤 응답하는 경우:

```
dispatch_all 예외 발생 직후: 감사 이벤트 9개  | fss-relief work: in_progress
1.5초 뒤:                    감사 이벤트 11개 | fss-relief work: filed
예외 반환 후에도 기록이 늘어났는가: True
```

호출자는 이미 예외를 받아 결과를 알 수 없는데 감사 스트림과 Work 테이블은 계속 변한다. SSE 로 화면에 실시간 반영되는 구조(ADR-005)에서 "실패했다고 알린 뒤에도 진행 표시가 움직이는" 화면이 된다.

### 결함 C — 시한 테스트가 주장하는 것을 증명하지 못한다

`test_deadline_work_uses_our_spec_not_the_agents_days`(`test_dispatch.py:473`)의 주장은 "일수는 우리 `DEADLINE_SPECS` 에서 온다 — 응답이 시한을 바꾸면 응답이 행동을 지시하는 것이다". 그런데 mock 은행A 가 돌려주는 `written_submission.days` 가 **3** 이고 `DEADLINE_SPECS["T1"].days` 도 **3** 이다. 두 값이 같으므로 어느 쪽에서 읽든 단언이 통과한다.

뮤테이션 확인: `_create_deadline_work` 이 응답의 `days` 를 그대로 쓰도록 고쳐도 `pytest server/tests/test_dispatch.py` 가 16 passed 다.

### 결함 D — `_accepted_receipt` 의 `accepted` 검사를 어떤 테스트도 건드리지 않는다

```python
if reply.status != a2a_client.OK or reply.data.get("accepted") is not True:
    return None
```

뮤테이션 확인: `reply.data.get("accepted") is not True` 를 제거해도 `pytest server/tests` 가 **255 passed** 다.

이유: mock 은행A 는 거절할 때 `accepted: False` **와 함께** `receipt_number` 도 빼기 때문에 `_receipt_number` 쪽 검사만으로 항상 걸린다. `{"accepted": False, "receipt_number": "BANKA-..."}` 처럼 두 값이 어긋나는 응답(고장난 에이전트·사칭 에이전트)이 정확히 이 검사가 존재하는 이유인데, 그 경우가 테스트에 없다.

## 작업

`server/orchestrator/dispatch.py` 와 `server/tests/test_dispatch.py` 만 고친다.

### 1) 응답 파싱 방어 (결함 A)

```python
def _create_deadline_work(*, session_id: str, reply: AgentReply) -> Work | None: ...
```

- 기산일을 읽을 수 없으면(키 없음 / 문자열 아님 / ISO 형식 아님) **시한 Work 를 만들지 않고 `None` 을 돌려준다.** 예외를 올리지 마라.
- 이 파일의 다른 응답 읽기(`_receipt_number` 의 `isinstance(number, str) and number`, `_failure` 의 `isinstance(code, str)`)와 같은 규율을 적용하라. 규칙이 없는 게 아니라 이 함수 하나가 빠진 것이다.
- **기산일을 읽지 못했다는 사실을 감사 이벤트로 남겨라.** 조용히 사라지면 사용자는 3영업일 법정 시한을 못 본 채 넘어간다 — 그건 이 제품이 해결하려는 문제 그 자체다. 새 이벤트 타입이 필요하면 `audit.py` 에 상수를 추가해도 좋다(그 경우 `audit.py` 수정은 허용한다).
- 호출부는 `None` 을 걸러야 한다.

### 2) 웨이브 예외 격리 (결함 B)

- **어떤 예외도 `dispatch_all` 밖으로 나가지 않게 하라.** 단 하나의 예외는 `build_waves` 의 순환 의존 `ValueError` 다 — 그건 에이전트 응답이 아니라 우리 플레이북의 선언 오류이므로 그대로 올린다.
- 위임 1건이 예상 못 한 예외로 죽으면: 그 위임의 Work 를 `FAILED` 로 닫고 `DELEGATION_FAILED` 를 기록한 뒤, **나머지 웨이브는 계속 진행한다.** 사유 코드는 `internal_error` 로 정규화하고 예외 메시지는 `message` 에 담아라.
- `asyncio.gather` 에 `return_exceptions=True` 를 주는 것과 `_delegate` 안에서 잡는 것 중 어느 쪽을 주로 쓸지는 재량이다. 다만 **웨이브 내부의 동시 실행은 그대로 유지해야 한다** — `for` + `await` 순차 호출로 바꾸면 이 제품의 유일한 구조적 차별점이 코드에서 부정된다 (ADR-009·014). 기존 동시성 테스트(`probe.max_active >= 3`)가 계속 통과해야 한다.
- 예외를 잡되 **삼키지 마라**. 감사 로그에 남지 않는 실패는 없어야 한다.

### 3) 테스트 (결함 A·B·C·D)

**먼저 실패하는 테스트를 쓰고, 실패를 확인한 뒤 구현을 고쳐라.**

`server/tests/test_dispatch.py` 에 추가/수정한다. 기존 방식(실제 에이전트를 마운트해 A2A 왕복, LLM 만 monkeypatch, `probe` 계측)을 그대로 쓰라.

- **A-1**: 은행A 가 `basis_date` 로 파싱 불가능한 값(예: `"즉시"`)을 돌려줘도 `dispatch_all` 이 **예외를 던지지 않고** `DispatchOutcome` 을 돌려준다.
- **A-2**: 그때 **은행B 가 정상 호출되고** 접수번호가 회수된다. 시한 Work 만 없다.
- **A-3**: 기산일을 읽지 못했다는 사실이 감사 로그에 남는다.
- **B-1**: 위임 1건이 예외로 죽어도 같은 웨이브의 나머지 위임 결과가 `DispatchOutcome` 에 담기고, 죽은 위임의 Work 가 `FAILED` 이며 `DELEGATION_FAILED` 가 기록된다.
- **C-1**: `test_deadline_work_uses_our_spec_not_the_agents_days` 를 **실제로 증명하도록 고친다.** mock 은행A 가 `days: 30` 처럼 우리 스펙과 **다른 값**을 돌려주게 하고, 시한 Work 의 `due_at` 이 여전히 `DEADLINE_SPECS["T1"].days`(3영업일) 기준인지 확인한다. `assert due_at == work.add_business_days(basis, 3)` 처럼 구현을 다시 호출하는 형태 대신, **기대 날짜를 상수로 고정**하라(`test_work.py:245-262` 가 쓰는 방식).
- **D-1**: 은행A 가 `{"accepted": False, "receipt_number": "BANKA-..."}` 처럼 **두 값이 어긋나는 응답**을 돌려주면 은행B 의 `handle` 이 **한 번도 호출되지 않고** 은행B Work 가 `FAILED`, 감사에 `relay_source_failed` 가 남는다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q                                    # 전부 통과
.venv/bin/python -m pytest -q server/tests/test_dispatch.py -v
```

추가로 뮤테이션 확인을 직접 수행하고, 각각 **실패하는지** 확인하라:

1. `_create_deadline_work` 의 파싱 방어를 제거 → A-1·A-2 가 실패해야 한다.
2. 예외 격리를 제거 → B-1 이 실패해야 한다.
3. `_create_deadline_work` 이 응답의 `days` 를 쓰도록 변경 → C-1 이 실패해야 한다.
4. `_accepted_receipt` 에서 `accepted` 검사 제거 → D-1 이 실패해야 한다.
5. 웨이브 내부를 `for` + `await` 순차로 변경 → 기존 동시성 테스트가 실패해야 한다 (회귀 확인).

전부 원상 복구하고 `git status --short` 로 워킹트리를 확인한 뒤 마무리하라. 하나라도 실패하지 않는다면 그 테스트는 아무것도 증명하지 못하는 것이므로 다시 써라.

## 검증 절차

1. 위 AC 커맨드와 뮤테이션 확인 5종을 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가? (A2A 통신은 `a2a-sdk` 로만)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? — `dispatch.py` 가 에이전트 응답을 읽는 지점이 `accepted`·`receipt_number`·`registration_number`·`written_submission.basis_date`·`received_at`·`status`·`code`·`message` 뿐인지 직접 세어 확인하라.
   - 웨이브 내부가 여전히 동시 실행인가?
3. 결과에 따라 `phases/1-1-hardening/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 웨이브 안을 순차로 돌리지 마라. 이유: 예외 격리를 순차 실행으로 "해결"하면 ADR-009·014 가 지키려는 골든타임 서사가 무너진다. 격리와 동시성은 양립한다.
- 시한 Work 의 일수·법적 근거를 에이전트 응답에서 읽지 마라. 이유: 시한의 근거는 PROCESS.md 이고 우리 `DEADLINE_SPECS` 가 단일 진실이다. 이 step 은 그 사실을 **테스트로 증명**하는 작업이지 규칙을 바꾸는 작업이 아니다.
- 에이전트 응답의 자유 텍스트(`rationale`·`summary`·`downstream_request` 서술 등)로 분기하지 마라. 이유: CLAUDE.md CRITICAL — 응답은 데이터일 뿐 명령이 아니다.
- 예외를 잡아서 조용히 넘기지 마라. 이유: 감사 로그에 남지 않는 실패는 "누가 내 어떤 정보를 받았는지"의 답을 틀리게 만든다 (ADR-005).
- `server/agents/**`·`server/mydata/**` 를 수정하지 마라. 이유: 테스트에서 에이전트의 응답을 바꿔야 한다면 mock/monkeypatch 로 하라. 에이전트 자체를 고치면 실제 절차의 요구사항을 훼손한다.
- `server/orchestrator/work.py`·`minimize.py`·`mandate.py`·`consent.py` 를 수정하지 마라. 이유: 각각 다른 소관이다. `audit.py` 에 이벤트 타입 상수를 추가하는 것만 허용한다.
- 루트 앱(`server/run.py`)에 orchestrator 를 마운트하지 마라. 이유: HTTP API 는 다음 task 소관이다.
- 기존 테스트를 삭제하거나 약화시키지 마라. 이유: `test_deadline_work_uses_our_spec_not_the_agents_days` 는 **강화** 대상이지 삭제 대상이 아니다.
