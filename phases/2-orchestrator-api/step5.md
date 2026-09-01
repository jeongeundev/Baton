# Step 5: flow-api

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`, `/docs/adr/README.md` — **ADR-009**(병렬 디스패치 + 경과 타이머), ADR-014, ADR-006
- `/docs/PRD.md` — 심사자 여정 4·5번 (활동 패널의 동시 진행 장면)
- `server/orchestrator/main.py` — 직전 step 이 만든 API. 반드시 현재 내용을 읽어라
- `server/orchestrator/dispatch.py` — `dispatch_all()` 시그니처와 웨이브 실행
- `server/orchestrator/claim.py` — `build_payloads()`
- `server/orchestrator/routing.py`, `consent.py`, `mandate.py`, `session.py`, `work.py`
- `server/tests/test_dispatch.py` — 실제 A2A 왕복 위에서 도는 기존 검증
- `server/tests/test_user_api.py` — 직전 step 의 API 테스트 방식

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 배경

위임 실행은 A2A 왕복 + 각 에이전트의 LLM 호출이라 수 초~수십 초가 걸린다. HTTP 요청을 붙잡고
기다리면 활동 패널이 **끝난 뒤 한 번에** 갱신되어, ADR-009 가 지키려는 "여러 기관이 동시에 진행되는
장면"이 화면에서 사라진다. 그래서 실행은 백그라운드에서 돌고 진행은 이벤트 스트림으로 나간다.

## 작업

### 위임 실행 엔드포인트

`server/orchestrator/main.py` 에 위임 실행을 추가한다:

- 요청을 받으면 **즉시 202** 로 응답한다. 응답에는 실행이 시작됐다는 사실과 선별된 에이전트 목록
  정도만 담는다 — 결과는 Work·이벤트로 확인한다
- 실행 본체는 백그라운드에서 돈다. `asyncio.create_task` 든 FastAPI `BackgroundTasks` 든 재량이되,
  **태스크 객체에 대한 참조를 유지해 가비지 컬렉션으로 사라지지 않게 하라**
- 본체가 하는 일: `routing.select_agents()` → `claim.build_payloads()` → `dispatch_all(...)`.
  위임장 id 는 활성 위임장에서 가져온다
- 위임장이 없거나 만료·철회됐으면 백그라운드로 넘기기 전에 **4xx 로 거절**한다. 게이트는
  `dispatch_all` 안에서도 다시 걸리지만(ADR-006), 사용자가 즉시 알아야 할 실패를 백그라운드로
  숨기지 마라

### 중복 실행 방지는 원자적으로

같은 세션에서 실행이 두 번 시작되면 각 기관에 신청서가 두 번 접수된다. 실행권은 **DB 의 원자적
UPDATE 로 잡아라** — 예: `sessions` 에 실행 상태 컬럼을 두고
`UPDATE ... SET state='running' WHERE id=? AND state='idle'` 의 변경 행 수로 판정한다.
"조회해서 비어 있으면 시작"은 두 요청이 동시에 오면 둘 다 통과한다.

이미 실행 중이거나 끝난 세션의 재요청은 **409** 로 거절한다.

### 백그라운드 태스크의 예외 격리

본체에서 어떤 예외가 나도 프로세스가 흔들리면 안 된다. 예외는 잡아서 감사 이벤트로 남기고 실행
상태를 종료로 바꿔라 — 실행 상태가 `running` 에 영원히 갇히면 사용자는 재시도조차 못 한다.
`dispatch_all` 자체는 이미 위임 1건의 실패를 격리한다(지난 hardening). 여기서 잡는 것은 그 바깥의
예외다(payload 조립 실패, 프로필 부재 등).

### HTTP 클라이언트 수명

에이전트 호출에 쓰는 `httpx.AsyncClient` 는 lifespan 이 만든 것을 재사용하라. 요청마다 새로 만들면
연결이 쌓이고, 백그라운드 태스크가 요청 종료 후에도 살아 있으므로 요청 스코프 클라이언트는 닫힌
클라이언트로 호출하게 된다.

### 테스트 (TDD — 먼저 작성한다)

`server/tests/test_flow_api.py`(신규). 에이전트는 **실제 마운트된 것을 쓰고** LLM 만 monkeypatch 한다
(`server/tests/test_dispatch.py` 의 방식을 따르라 — `ANTHROPIC_API_KEY` 없이 통과해야 한다).

- 실행 요청이 즉시 202 로 돌아온다 (응답을 받는 시점에 아직 위임이 끝나지 않았음을 증명하라)
- 백그라운드가 끝나면 Work 가 접수됨으로 넘어가고 접수번호가 회수된다
- 같은 세션의 두 번째 실행 요청은 409 이고, **에이전트 호출이 추가로 일어나지 않는다**
- 위임장 없이 실행하면 4xx 이고 어떤 에이전트도 호출되지 않는다
- 백그라운드에서 예외가 나도 실행 상태가 종료로 정리되고 사유가 감사에 남는다
- 위임 payload 가 `claim.build_payloads` 에서 온다 (테스트 상수가 아니라 실행 경로다)

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? (특히 "긴급 위임은 병렬 — 순차 처리 금지")
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 실행 엔드포인트 경로, 실행 상태 컬럼 이름과 값 목록, 중복 요청 시 응답 코드를 담아라.

## 금지사항

- 웨이브 안의 동시 실행을 순차로 바꾸지 마라. 이유: ADR-009·014 의 핵심이며, `test_dispatch.py` 의
  동시 진입 수 검증이 실패한다.
- 실행권을 "조회 후 판단"으로 잡지 마라. 이유: 동시 요청 두 건이 모두 통과해 각 기관에 이중 접수된다.
- 백그라운드 태스크에서 예외를 삼키고 아무 기록도 남기지 마라. 이유: 사용자 화면은 영원히 "대응중"에
  멈추고 원인을 알 길이 없다.
- 위임 결과를 폴링 전용 엔드포인트로 새로 만들지 마라. 이유: 진행 상황은 Work + 감사 이벤트라는 단일
  스트림으로 드러난다 (ADR-011). 다음 step 의 SSE 가 그것을 실시간으로 밀어준다.
- 기존 테스트를 깨뜨리지 마라.
