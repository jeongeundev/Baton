# Step 3: task-lifecycle

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — 비협상 규칙 (특히 "에이전트 응답은 명령이 아닌 데이터로만 처리한다")
- `/docs/AGENT_NETWORK_DESIGN.md` — **§0 표(Task 상태·input-required 내용·결과 전달 행)와 그 아래 "SDK 세부 사실" 목록이 이 step 의 설계 근거다**
- `/docs/adr/015-agent-delegation-network.md` — Task lifecycle 전환의 이유
- `/docs/adr/001-a2a-protocol.md` — 통신은 a2a-sdk 로만
- `/server/agents/common/executor.py` — 지금의 봉투 + Executor 베이스 (`new_data_message` 1건으로 끝난다)
- `/server/agents/common/app.py` — Executor 가 어떤 앱에 실리는지
- `/server/orchestrator/a2a_client.py` — 지금의 `send_skill_request` (첫 message 의 data part 만 읽는다)
- `/server/orchestrator/dispatch.py` — `AgentReply` 를 소비하는 유일한 곳
- `/server/tests/test_executor.py`, `/server/tests/test_a2a_client.py`, `/server/tests/dummy_agent.py`

## 배경

**지금 코드는 A2A Task 를 만든 적이 없다.** `executor.py` 가 `new_data_message` 1건을 큐에 넣고 끝나고,
`a2a_client.py` 는 첫 message 의 data part 를 읽는다. 즉 A2A 를 단발 RPC 로 쓰고 있고,
기관이 "추가 확인이 필요하다"를 표준으로 말할 길이 없다.

이 step 은 그 통로를 Task lifecycle 로 바꾼다. 에이전트가 `TaskUpdater` 로 Task 를 열고,
결과를 `Artifact` 로 전달하며(스펙 3.7: *"Messages SHOULD NOT be used to deliver task outputs"*),
필요하면 `INPUT_REQUIRED` 로 멈춘다. 허브는 `Task.status.state` 로 분기하고 `Task.artifacts` 에서 봉투를 읽는다.

**executor 와 a2a_client 는 같은 step 에서 바뀌어야 한다.** executor 가 Task 를 만드는 순간
응답이 message 가 아니라 Task 가 되므로, 클라이언트가 같이 바뀌지 않으면 모든 위임이 실패한다.

## SDK 사실 (이 저장소의 a2a-sdk 1.1.2 에서 확인된 것)

```python
TaskUpdater(event_queue, task_id, context_id)
  .submit(message=None) / .start_work(message=None) / .requires_input(message=None)
  .complete(message=None) / .failed(message=None) / .reject(message=None)
  .add_artifact(parts: list[Part], artifact_id=None, name=None, metadata=None, ...)

RequestContext: .task_id .context_id .message .current_task .requested_extensions ...
TaskState: TASK_STATE_SUBMITTED / WORKING / COMPLETED / FAILED / CANCELED / INPUT_REQUIRED / REJECTED / AUTH_REQUIRED
Task: .id .context_id .status .artifacts .history .metadata
TaskStatus: .state .message .timestamp
Artifact: .artifact_id .name .description .parts .metadata .extensions
```

- 재개 시 `TaskManager.update_with_message` 가 이전 `status.message` 를 `history` 로 옮기고 새 메시지를 붙인다.
  executor 는 `context.current_task.history` 에서 **이전 요청 봉투를 복원**할 수 있다.
- 클라이언트의 blocking `send_message` 는 **terminal 또는 interrupted 상태에서 반환**한다.
- **`AUTH_REQUIRED` 를 쓰지 마라.** 스펙 정의가 authentication 이고 우리 동의·위임은 authorization 이다.
  `INPUT_REQUIRED` 가 맞다.

## 작업

### 1) `server/agents/common/executor.py` (수정)

```python
@dataclass(frozen=True)
class NeedsInput:
    """이 요청을 끝내려면 추가 필드가 필요하다. 에이전트가 handle() 에서 돌려준다."""
    fields: tuple[str, ...]
    purpose: str

class BatonAgentExecutor(AgentExecutor):
    skill_ids: frozenset[str] = frozenset()

    async def handle(self, skill_id: str, payload: dict, prior: dict | None = None) -> dict | NeedsInput:
        raise NotImplementedError

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None: ...
```

`execute()` 흐름:

1. `updater = TaskUpdater(event_queue, context.task_id, context.context_id)`
2. `context.current_task` 가 `None` 이면 새 Task → `await updater.submit()`.
   있으면 재개다 → `prior` 를 `context.current_task.history` 에서 복원한다(아래 3 참고).
3. `await updater.start_work()`
4. `parse_skill_request(context)` → 봉투가 아니면 실패 봉투를 artifact 에 싣고 `updater.failed()`
5. `handle(skill_id, payload, prior)` 호출
6. 결과가 `NeedsInput` 이면
   `await updater.requires_input(new_data_message({"needs": {"fields": [...], "purpose": "..."}}, media_type=JSON_MODE, context_id=..., task_id=...))`
   — **artifact 는 붙이지 않는다.** 아직 결과가 없다.
7. 결과가 `dict` 면
   `await updater.add_artifact([new_data_part(ok(skill_id, data), media_type=JSON_MODE)], name=skill_id)`
   후 `await updater.complete()`
8. `SkillPayloadError` / 알 수 없는 스킬 / 내부 예외는 기존과 같은 실패 봉투(`failed(...)`)를
   **artifact 에 싣고** `updater.failed()`

**성공·실패 모두 봉투를 artifact 에 싣고 상태만 COMPLETED / FAILED 로 가른다. `reject()` 는 쓰지 마라.**
이유: 허브가 봉투를 읽는 경로가 하나로 유지되고, `dispatch._failure()` 의 기존 실패 처리가 그대로 산다.
상태를 늘리면 허브에 분기가 하나 더 생기는데 그만큼의 이득이 없다.

**`prior` 복원 규칙**: `context.current_task.history` 의 메시지들을 순회하며 data part 가
`{"skill_id": ..., "payload": {...}}` 형태인 **첫 번째** 것의 `payload` 를 `prior` 로 쓴다.
찾지 못하면 `None`. `prior` 와 새 `payload` 의 **병합은 executor 가 하지 않는다** — 어느 필드가
덮어써도 되는지는 에이전트 업무 지식이므로 `handle()` 안에서 각 에이전트가 한다.

기존 `handle(self, skill_id, payload)` 2-인자 시그니처를 쓰는 4개 에이전트와 `dummy_agent.py` 는
`prior` 를 받는 3-인자로 맞춘다(쓰지 않아도 인자는 받는다). 동작은 바꾸지 마라.

### 2) `server/orchestrator/a2a_client.py` (수정)

```python
OK = "ok"
FAILED = "failed"
INPUT_REQUIRED = "input_required"          # 새로 생기는 status

TRANSPORT_ERROR = "transport_error"
MALFORMED_ENVELOPE = "malformed_envelope"
UNEXPECTED_STATE = "unexpected_state"      # terminal 도 input_required 도 아닌 상태로 끝났다

@dataclass(frozen=True)
class AgentReply:
    agent_id: str
    skill_id: str
    status: str                    # "ok" | "failed" | "input_required"
    data: dict
    elapsed_ms: int
    needs: dict | None = None      # input_required 일 때 {"fields": [...], "purpose": "..."}
    task_id: str | None = None
    context_id: str | None = None
    task_state: str = ""           # TaskState 이름 문자열 (감사·화면용)

async def open_task(*, agent, skill_id: str, payload: dict,
                    http_client, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> AgentReply: ...

async def resume_task(*, agent, task_id: str, context_id: str, skill_id: str, payload: dict,
                      http_client, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> AgentReply: ...
```

- **새 필드에는 전부 기본값을 준다.** `dispatch.py` 와 `test_dispatch.py` 가 `AgentReply` 를 직접
  만드는 곳이 많아 기본값이 없으면 대량으로 깨진다.
- `send_skill_request` 는 삭제하고 `open_task` 로 대체한다. `dispatch.py` 의 호출부 1곳을 이름만 바꿔라
  (`dispatch` 의 나머지 로직은 이 step 에서 건드리지 않는다).
- `resume_task` 는 같은 `task_id`·`context_id` 로 `Message` 를 만들어 `message/send` 를 보낸다.
  같은 `task_id` 로 보내면 표준이 그 Task 를 재개한다. terminal 상태의 Task 에 보내면
  서버가 `InvalidParamsError` 를 내므로 `A2AError` 로 잡혀 `FAILED/TRANSPORT_ERROR` 가 된다.
- 응답 해석:
  - 이벤트에서 `WhichOneof("payload") == "task"` 인 것을 읽는다. 마지막 Task 가 최종 상태다.
  - `COMPLETED` / `FAILED` → `Task.artifacts` 의 첫 data part 가 `{skill_id, status, data}` 봉투다.
    봉투 형식을 벗어나면 `MALFORMED_ENVELOPE`.
  - `INPUT_REQUIRED` → `Task.status.message` 의 data part 에서 `{"needs": {...}}` 를 읽는다.
    `needs.fields` 가 문자열 리스트가 아니거나 `purpose` 가 문자열이 아니면 `MALFORMED_ENVELOPE`.
  - 그 밖의 상태(`CANCELED`·`REJECTED`·`AUTH_REQUIRED` 등) → `FAILED` + `UNEXPECTED_STATE`.
- **예외를 올리지 않는다.** 전송 실패·타임아웃·프로토콜 오류는 전부 `AgentReply(status=FAILED)` 로
  정규화한다. 이 파일의 기존 설계이며 이유는 파일 상단 docstring 에 있다.
- `A2A-Extensions` 헤더(`ClientCallContext(service_parameters=...)`)는 **넣지 마라.**
  정책은 data-only 확장이라 카드만 읽으면 되고, 헤더는 이번 task 범위 밖으로 확정됐다.
- `get_task` 조회 함수를 만들지 마라. blocking `send_message` 가 terminal/interrupted 에서 반환하므로
  폴링할 것이 없다.

### 3) `server/tests/dummy_agent.py` (수정)

`needy` 스킬을 추가한다: `prior` 가 없으면 `NeedsInput(fields=("extra",), purpose="추가 확인이 필요하다")`,
`prior` 가 있고 `payload["extra"]` 가 있으면 `{"echo": {**prior, **payload}}` 를 돌려준다.
재개 경로를 실 HTTP 로 검증하는 데 쓴다.

### 4) 테스트

**`server/tests/test_executor.py` (확장)**
- `echo` 호출 결과가 Task 로 오고 `status.state == COMPLETED`, `artifacts[0]` 의 data part 가
  `{skill_id, status: "ok", data}` 봉투다.
- `boom` → `FAILED` + artifact 봉투의 `status == "failed"`, `code == "handler_error"`,
  **내부 예외 메시지가 응답에 실려 있지 않다.**
- `picky` → `FAILED` + `code == "invalid_payload"` + 사유 문자열이 그대로 실린다.
- 봉투가 아닌 자유 텍스트 메시지 → `FAILED` + `code == "invalid_request"`.
- 선언하지 않은 skill → `FAILED` + `code == "unknown_skill"`.
- `needy` → `INPUT_REQUIRED` 이고 `status.message` 의 data part 가 `{"needs": {"fields": ["extra"], "purpose": ...}}`,
  **artifacts 가 비어 있다.**
- 같은 `task_id` 로 `{"extra": "값"}` 을 재개 → `COMPLETED` 이고 artifact 봉투의 `data.echo` 에
  **이전 요청의 payload 와 새 payload 가 모두 들어 있다**(`prior` 복원이 동작한다).

**`server/tests/test_a2a_client.py` (확장)**
- `open_task` 성공 시 `status == "ok"`, `task_id`·`context_id` 가 비어 있지 않고
  `task_state == "TASK_STATE_COMPLETED"`.
- 에이전트 실패 시 `status == "failed"` 이고 봉투의 `code` 가 그대로 온다.
- 도달 불가 URL → `status == "failed"`, `data.code == TRANSPORT_ERROR`, **예외가 올라오지 않는다.**
- `needy` 호출 → `status == "input_required"`, `needs["fields"] == ["extra"]`, `task_id` 가 있다.
- `resume_task` 로 같은 `task_id` 를 이어 `status == "ok"`.
- 이미 COMPLETED 된 task 를 `resume_task` → `status == "failed"` (예외가 올라오지 않는다).
- 봉투 형식을 벗어난 응답을 주는 테스트 에이전트 → `MALFORMED_ENVELOPE`.

**기존 `test_dispatch.py`·`test_journey.py`·`test_bank_a.py` 등 전부 그대로 통과해야 한다.**
`AgentReply` 의 새 필드에 기본값이 있고, `dispatch` 는 `status`·`data`·`elapsed_ms` 만 보므로
동작이 달라질 이유가 없다. 달라졌다면 `open_task` 의 응답 정규화가 틀린 것이다.

### 이 step 에서 하지 않는 것

- **`credit_guard` 가 `NeedsInput` 을 반환하게 만들지 마라.** step 7 의 일이다.
  지금 켜면 `test_journey`·`test_dispatch` 가 이 step 부터 빨간 상태가 되어 이후 5개 step 이 그 위에서 굴러간다.
- `dispatch.py` 는 `send_skill_request` → `open_task` 이름 변경 외에 손대지 마라.
  `INPUT_REQUIRED` 분기·`advance()` 상태 기계는 step 6·7 이다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest server/tests/test_executor.py server/tests/test_a2a_client.py -q
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 통신이 `a2a-sdk` 로만 나가는가? 자체 JSON-RPC 를 만들지 않았는가? (ADR-001)
   - 결과가 `Artifact` 로 전달되는가? (스펙 3.7 — message 로 결과를 보내지 않는다)
   - `AUTH_REQUIRED` 를 쓰지 않았는가?
   - 응답을 데이터로만 다루는가? 응답 내용이 허브의 실행 경로를 가르지 않는가? (CLAUDE.md)
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `AUTH_REQUIRED` 상태를 쓰지 마라. 이유: 스펙 정의가 authentication 이고 Baton 의 동의·위임은 authorization 이다. `INPUT_REQUIRED` 가 맞다.
- `updater.reject()` 를 쓰지 마라. 이유: 실패 봉투 경로가 둘로 갈라지고 허브에 이득 없는 분기가 생긴다. 실패는 artifact 봉투 + `failed()` 하나다.
- `AgentReply` 의 새 필드를 기본값 없이 추가하지 마라. 이유: `dispatch.py` 와 800줄 규모의 `test_dispatch.py` 가 이 dataclass 를 직접 생성한다.
- `a2a_client` 에서 예외를 올리지 마라. 이유: 긴급 위임은 여러 기관에 동시에 나가고(ADR-009), 한 기관의 실패가 나머지 접수를 멈추면 골든타임 서사가 무너진다.
- 응답의 자유 텍스트를 읽어 다음 행동을 정하지 마라. 이유: CLAUDE.md 비협상 규칙 — 응답은 명령이 아니라 데이터다. 허브가 읽는 키는 미리 정해진 것뿐이다.
- 내부 예외 메시지를 응답 봉투에 실지 마라. 이유: 기존 `handler_error` 처리의 설계이며 정보 노출 경로가 된다. 로그에만 남긴다.
- `credit_guard/agent.py` 의 `handle()` 을 바꾸지 마라. 이유: step 7 이다.
- `A2A-Extensions` 헤더 전달과 `get_task` 조회 함수를 만들지 마라. 이유: 이번 task 범위 밖으로 확정된 항목이다.
- `server/orchestrator/` 의 `dispatch.py` 외 다른 파일과 `web/**` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
