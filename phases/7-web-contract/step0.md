# Step 0: contract-fixtures

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/DEVELOPMENT.md`
- `server/tests/test_journey.py` — 이 step 이 재사용할 여정과 fake LLM 주입 방식이 전부 여기 있다. 특히 `client` 픽스처의 `fake_agent_llm`, `_start_and_diagnose`, `test_judge_journey_closes_the_loop_and_registration_changes_routing` 을 정독하라.
- `server/tests/conftest.py` — 모든 테스트는 `tmp_path` 의 빈 DB 에서 시작한다
- `server/orchestrator/main.py` — 캡처 대상 응답을 만드는 곳
- `server/orchestrator/audit.py` — 이벤트 타입 목록
- `web/src/lib/api.ts` — web 이 실제로 부르는 엔드포인트 목록
- `web/src/types/api.ts` — 지금 web 이 믿고 있는 계약 (틀렸다. 이 step 에서는 고치지 않는다)

## 배경

task 6 에서 서버가 capability 기반 A2A 위임 네트워크로 바뀌었고, 그 task 는 `web/**` 수정을 금지했다.
그래서 web 은 옛 계약을 믿고 있고 화면은 런타임에 크래시한다. 그런데 **web 테스트는 전부 통과한다** —
테스트 픽스처를 손으로 썼기 때문에 서버 응답이 바뀌어도 조용하다.

이 step 은 web 코드를 고치지 않는다. 대신 **서버가 실제로 반환하는 JSON 을 캡처해 파일로 고정하고,
그 파일이 실제 응답과 구조가 같은지 서버 테스트가 계속 지키게 한다.** 이후 step 들이 이 JSON 을
픽스처로 쓰기 때문에, 손으로 쓴 픽스처가 화면의 죽음을 가리는 일이 구조적으로 재발하지 않는다.

## 작업

### 1. `web/src/fixtures/*.json` — 실제 응답 스냅샷 (신규 디렉토리)

`test_journey.py` 와 같은 방식으로 앱을 띄우고(`run.create_root_app()` + `fake_agent_llm` +
`ANTHROPIC_API_KEY` 삭제), 심사자 여정을 처음부터 끝까지 한 번 돌면서 아래 시점의 응답 본문을
그대로 JSON 파일로 저장한다. 파일명과 캡처 시점은 아래를 그대로 따른다.

| 파일 | 캡처 시점 |
|---|---|
| `started-session.json` | `POST /sessions` (201) |
| `session.json` | `GET /sessions/{id}` |
| `diagnosis.json` | `GET /sessions/{id}/diagnosis` (진단 실행 후) |
| `consent-card-before-registration.json` | credit-guard **등록 전** `GET /consent-card` — `identity_block` 이 `skipped` 에 `not_found` 로 들어있는 상태 |
| `registration-rejected.json` | `POST /registry` 를 `https://untrusted.example/agent` 로 호출한 422 응답 |
| `registry.json` | credit-guard 등록 후 `GET /registry` |
| `consent-card.json` | credit-guard **등록 후** `GET /consent-card` — step 4개, `suspend` 는 `binding: "pending"` |
| `inbox-consent.json` | 동의 전 `GET /inbox` |
| `granted-consent.json` | `POST /consent` (201) |
| `inbox-mandate.json` | 동의 후 위임장 전 `GET /inbox` |
| `issued-mandate.json` | `POST /mandate` (201) |
| `dispatch-started.json` | `POST /dispatch` (202) |
| `works-awaiting-input.json` | 위임 4건이 `in_progress` 를 벗어난 직후 `GET /works` — `identity_block` Work 가 `awaiting_input` |
| `inbox-input-required.json` | 같은 시점 `GET /inbox` — `input_required` 항목 포함 |
| `works-completed.json` | `POST /works/{id}/resume` `{"approve": true}` 후 `awaiting_input` 이 사라진 시점 `GET /works` |
| `inbox-completed.json` | 같은 시점 `GET /inbox` |
| `requests.json` | 같은 시점 `GET /requests/bank-a` |
| `stats.json` | 같은 시점 `GET /stats/bank-a` |
| `events.json` | `audit.list_events(session_id=..., since_id=0)` 를 `dataclasses.asdict` 로 직렬화한 리스트 |
| `meta.json` | `GET /meta` |

`events.json` 만 HTTP 응답이 아니다. `GET /events` 는 끝나지 않는 SSE 스트림이라 테스트에서 통째로
읽을 수 없고, `main.py` 의 `stream_user_events` 가 각 `data:` 줄에 싣는 것이 정확히
`asdict(AuditEvent)` 다. 이 사실을 `events.json` 을 만드는 코드 옆에 주석으로 남겨라.

### 2. `server/tests/test_web_contract.py` (신규)

여정을 한 번 돌면서 위 응답들을 만들고, `web/src/fixtures/` 의 같은 이름 파일과 **구조**를 대조하는
테스트를 작성한다. 시그니처 수준의 골격은 아래와 같고 내부 구현은 재량이다.

```python
FIXTURE_DIR = Path(__file__).resolve().parents[2] / "web" / "src" / "fixtures"
WRITE_ENV = "BATON_WRITE_WEB_FIXTURES"


def shape(value): ...
    """값을 지우고 키·타입 골격만 남긴다.
    dict -> 키 정렬한 dict, list -> 원소 shape 의 중복 제거·정렬된 리스트,
    None -> "null", 그 밖 -> 타입 이름."""


def check(name: str, payload) -> None: ...
    """WRITE_ENV 가 없으면 픽스처와 shape 를 비교해 assert.
    있으면 shape 가 다를 때만 파일을 덮어쓰고 무엇이 바뀌었는지 출력."""
```

핵심 규칙:

- **값이 아니라 구조를 비교한다.** UUID·타임스탬프·소요시간은 실행마다 달라진다. 리스트는 원소
  shape 의 집합으로 비교한다 — `inbox` 는 항목 타입마다 키가 다르고 `works` 는 `detail` 이 kind 마다
  다르므로 첫 원소만 보면 계약의 대부분을 놓친다. 병렬 디스패치 때문에 `works` 순서가 실행마다
  흔들릴 수 있는데, 집합 비교라면 이것이 실패를 만들지 않는다.
- **기본은 검증 전용이다.** `BATON_WRITE_WEB_FIXTURES` 가 없으면 어떤 경우에도 파일을 쓰지 마라.
- **갱신 모드에서도 shape 가 같으면 덮어쓰지 마라.** 값만 달라진 파일까지 다시 쓰면 "무엇이
  바뀌었는지"가 노이즈에 묻힌다. 실제로 구조가 달라진 파일만 쓰고, 그 파일 이름과 달라진 키를
  stdout 에 출력하라.
- 픽스처 파일이 없는 상태에서 갱신 모드가 아니면 **테스트가 실패해야 한다.** 없는 파일을 조용히
  건너뛰면 잠금장치가 아니다.

### 3. 첫 픽스처 생성

`BATON_WRITE_WEB_FIXTURES=1` 로 한 번 실행해 20개 파일을 만든 뒤, 환경변수 없이 다시 실행해
초록불인지 확인한다. 생성된 JSON 은 사람이 읽을 수 있게 `ensure_ascii=False`, `indent=2` 로 쓰고
끝에 개행을 넣는다.

## Acceptance Criteria

```bash
BATON_WRITE_WEB_FIXTURES=1 .venv/bin/python -m pytest server/tests/test_web_contract.py -q -s
.venv/bin/python -m pytest server/tests/test_web_contract.py -q
ls web/src/fixtures/*.json | wc -l          # 20
.venv/bin/python -m pytest -q                # 기존 서버 테스트 전부 통과
npm run test                                 # web 테스트는 건드리지 않았으므로 그대로 통과
npm --prefix web run build
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. `web/src/fixtures/consent-card.json` 을 열어 아래를 눈으로 확인한다:
   - `steps` 가 4개이고 `suspend` 의 `binding` 이 `"pending"`, `role` 이 `"은행A가 확인한 수취은행"` 이다
   - 각 step 에 `capability`·`capability_name`·`fields` 가 있다
   - `scope` 는 `{workflow_id, steps}` 이고 `agents`·`grants`·`fields` 키는 없다
3. `web/src/fixtures/works-awaiting-input.json` 에 `status: "awaiting_input"` 인 Work 가 있고
   `inbox-input-required.json` 에 `type: "input_required"` 항목이 있는지 확인한다.
4. 아키텍처 체크리스트:
   - 금융 상세 mock 데이터를 `server/agents/*` 밖으로 옮기지 않았는가?
   - 새 의존성을 추가하지 않았는가?
5. 결과에 따라 `phases/7-web-contract/index.json` 의 step 0 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `web/src/` 아래에서 `fixtures/` 말고 다른 파일을 수정하지 마라. 이유: 타입과 컴포넌트는 step 1~3 의
  범위이고, 이 step 에서 함께 건드리면 계약 스냅샷이 맞는지 web 이 도는지가 한 커밋에 섞여
  어느 쪽이 깨졌는지 알 수 없게 된다.
- `server/orchestrator/**` 를 수정하지 마라. 이유: 이 step 은 현재 계약을 **기록**하는 것이지 바꾸는
  것이 아니다. 응답이 이상해 보여도 그대로 캡처하고, 문제는 summary 에 적어라.
- 실제 Anthropic API 를 호출하지 마라. `test_journey.py` 처럼 `ANTHROPIC_API_KEY` 를 지우고
  `server.agents.common.llm` 을 fake 로 대체하라. 이유: 유료이고, 응답이 매번 달라 구조 비교가
  불안정해진다.
- 픽스처를 손으로 쓰거나 손으로 고치지 마라. 이유: 이 task 가 존재하는 이유가 정확히 그것이다.
- 기존 테스트를 깨뜨리지 마라.
