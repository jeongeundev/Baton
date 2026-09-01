# Step 0: live-smoke

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/adr/README.md` — 특히 ADR-003(LLM은 `claude-opus-5` + SDK tool runner), ADR-008(이기종 에이전트), ADR-009(병렬 디스패치), ADR-014(웨이브 병렬 + 허브 중계)
- `server/agents/common/llm.py` — 에이전트 LLM 호출 헬퍼 (`ask_structured`)
- `server/orchestrator/brain.py` — Claude tool runner 루프
- `server/orchestrator/dispatch.py` — 웨이브 계산·병렬 디스패치·은행A→은행B 중계
- `server/tests/test_journey.py` — fake LLM 으로 심사자 여정 1~7 을 검증하는 기존 테스트. **이번 step 의 실호출 테스트는 이 파일의 HTTP 호출 시퀀스를 그대로 따른다**
- `server/tests/test_run.py` — 앱 일괄 기동과 실제 HTTP A2A 왕복 검증 방식
- `server/run.py`, `server/tests/conftest.py`
- `pyproject.toml` (루트) — pytest 설정

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 배경 (이 step 이 존재하는 이유)

이 프로젝트의 백엔드 테스트 410개는 **전부 LLM 을 fake 로 대체한다**. `test_journey.py` 조차 fixture 첫 줄에서
`monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)` 로 키를 지우고 가짜 응답 함수를 주입한다.
따라서 실제 Anthropic API 위에서 이 시스템이 동작하는지는 **한 번도 검증된 적이 없다.** 배포 전에
이것을 검증하는 것이 이 step 의 유일한 목적이다.

특히 다음 두 지점이 실호출에서 깨질 수 있다. `claude-opus-5` 는 thinking 이 기본 on(adaptive)이며
thinking 토큰이 `max_tokens` 를 함께 소비하기 때문이다 — fake 테스트로는 절대 드러나지 않는다:

1. `server/agents/common/llm.py` 의 `MAX_TOKENS = 4000` — json_schema 응답이 중간에서 잘리면
   `json.loads(text)` 가 실패한다.
2. `server/orchestrator/brain.py` 의 `MAX_TOKENS = 2000` — tool runner 루프가 텍스트 블록 없이
   끝나면 `ValueError("brain 응답에 텍스트 블록이 없다")` 가 난다.

## 사전 조건 — 키가 없으면 blocked

`ANTHROPIC_API_KEY` 가 있어야 이 step 을 수행할 수 있다. 아래 순서로 확인하라:

1. 루트 `.env` 파일에 `ANTHROPIC_API_KEY=` 값이 채워져 있는가 (`.env` 는 `.gitignore` 대상이다).
2. 없다면 셸 환경변수 `ANTHROPIC_API_KEY` 가 설정돼 있는가.

둘 다 없으면 **코드를 한 줄도 만들지 말고 즉시 중단**하고 `phases/5-deploy/index.json` 의 step 0 을
`"status": "blocked"`, `"blocked_reason": "ANTHROPIC_API_KEY 가 없어 실 LLM 검증을 수행할 수 없다. 루트 .env 에 키를 채우고 재실행하라"` 로 기록하라.

## 작업

### 1. 루트 `pyproject.toml` — live 마커 등록과 기본 제외

`[tool.pytest.ini_options]` 에 아래를 추가한다:

- `markers = ["live: 실제 Anthropic API 를 호출한다 (유료). 기본 실행에서 제외된다"]`
- `addopts = "-m 'not live'"`

`addopts` 의 `-m` 은 커맨드라인의 `-m` 으로 덮어써진다. 즉 `pytest -q` 는 live 를 건너뛰고,
`pytest -m live -q` 는 live 만 돈다. **이 동작을 AC 에서 실제로 확인하라** — 덮어쓰기가 되지 않으면
다른 방식(예: `-p no:cacheprovider` 대신 `deselect`, 또는 conftest 의 `pytest_collection_modifyitems`)으로
같은 결과를 만들되, "기본 실행에서 유료 호출이 절대 일어나지 않는다"는 성질은 반드시 지켜라.

### 2. `server/tests/test_live_journey.py` 신규 작성

모듈 전체에 `pytestmark = pytest.mark.live` 를 건다.

fixture 는 `test_run.py` / `test_journey.py` 의 방식을 따른다:

- `run.create_root_app()` 으로 실제 배포 앱을 만들고 `app.router.lifespan_context(app)` 안에서
  `httpx.ASGITransport` 로 호출한다 — **HTTP 인터페이스는 인메모리, 외부 Anthropic API 만 실호출**이다.
- `BATON_DB_PATH` 를 `tmp_path` 아래로 지정해 로컬 개발 DB(`server/data/baton.db`)를 오염시키지 마라.
- `ANTHROPIC_API_KEY` 는 **지우지 마라**. `python-dotenv` 로 루트 `.env` 를 로드해야 할 수도 있다
  (`server/run.py` 의 `load_dotenv()` 는 `__main__` 블록에만 있다). 키가 없으면 `pytest.skip` 한다.
- LLM 호출은 fake 로 대체하지 마라. 이 파일에서 `monkeypatch` 로 `llm.ask_structured` 나
  `brain` 의 클라이언트를 가로채는 코드가 등장하면 이 step 은 실패한 것이다.

테스트 본문은 `test_journey.py` 의 HTTP 시퀀스를 그대로 따른다. 최소한 아래를 통과해야 한다:

1. `POST /sessions` → 마이데이터 수신·프로필 저장
2. `POST /sessions/{id}/diagnosis` → **실제 LLM 이 만든** 진단 카드에 이상거래가 잡힌다
3. `POST /sessions/{id}/registry` 로 credit-guard 를 등록해 라우팅이 4개 기관으로 늘어난다
4. `GET /sessions/{id}/consent-card` → `POST /consent` → `POST /mandate`
5. `POST /sessions/{id}/dispatch` → 웨이브 병렬 디스패치가 끝날 때까지 대기
   (`GET /sessions/{id}/works` 폴링 또는 SSE `GET /sessions/{id}/events`)
6. 위임된 모든 기관이 접수번호를 반환했고, 은행B 가 은행A 의 접수번호를 이어받았음을 확인
7. `POST /sessions/{id}/report-number` → `POST /requests/{agent_id}/{work_id}/ack` 로 환류
8. `POST /sessions/{id}/brain/question` → 답변 텍스트가 비어 있지 않다
9. `GET /sessions/{id}/brain/response-plan` → 대응 플랜이 생성된다

각 구간의 소요시간을 `time.monotonic()` 으로 재고, 테스트 끝에 구간별 초 단위 표를 `print` 한다.
표에는 최소한 [진단 / 디스패치 전체 / brain 질의 / 대응 플랜 / 총합]이 들어가야 한다. **이 수치가
이 step 의 핵심 산출물이다** — 데모에서 심사자가 몇 초를 기다리는지가 여기서 처음 드러난다.

### 3. 실패 시 교정

실호출이 실패하면 아래 범위 안에서 고쳐라:

- `llm.py` / `brain.py` 의 `MAX_TOKENS` 상향 (thinking 토큰이 캡을 공유하는 것이 원인일 때)
- `llm.py` / `brain.py` 의 프롬프트·json_schema 교정 (모델이 스키마를 못 맞출 때)
- `output_config` 의 `effort` 조정 (지연이 데모에 쓸 수 없을 만큼 클 때)
- A2A / httpx 클라이언트 타임아웃 상향

교정할 때마다 그 이유를 코드 주석 한 줄로 남겨라 — 다음 사람이 fake 테스트만 보고 되돌리지 않도록.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q                 # live 제외. 기존 410개가 그대로 통과하고 유료 호출이 0건
.venv/bin/python -m pytest -m live -q -s      # 실 LLM 여정 통과 + 구간별 소요시간 출력
npm run test                                  # web 무영향 확인
npm run lint
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. `pytest -q` 실행 중 Anthropic API 호출이 일어나지 않는지 확인한다 (수집된 테스트 수가
   `test_live_journey.py` 만큼 줄어들고 실행 시간이 기존과 같은 수준이어야 한다).
3. 아키텍처 체크리스트를 확인한다:
   - ADR-003 의 모델(`claude-opus-5`)과 "brain 은 읽기 전용 도구만" 원칙을 유지했는가?
   - ADR-014 의 웨이브 순서(은행A·금감원·명의보호 동시 → 은행B 중계)가 실호출에서도 성립하는가?
   - CLAUDE.md CRITICAL 규칙(에이전트 응답은 데이터로만 처리, 전체 브로드캐스트 금지)을 위반하지 않았는가?
4. 결과에 따라 `phases/5-deploy/index.json` 의 step 0 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary"` 에 **측정된 구간별 소요시간과 교정한 파라미터를 반드시 포함**한다 (다음 step 들이 이 수치를 배포 문서와 타임아웃 설정에 쓴다)
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message"` 에 실제 API 응답·예외를 적는다
   - 키 부재 등 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason"` 기록 후 즉시 중단

## 금지사항

- 기존 fake LLM 테스트(`test_journey.py`, `test_brain.py`, `test_llm.py` 등)를 실호출로 바꾸지 마라. 이유: 기본 `pytest` 실행과 CI 가 매번 유료 호출을 하게 되고, 결정론적 회귀 검증이 사라진다.
- 새 실호출 테스트를 `live` 마커 없이 두지 마라. 이유: 같은 이유로 기본 실행이 유료가 된다.
- `MODEL` 을 `claude-opus-5` 이외의 값으로 바꾸지 마라. 이유: ADR-003 의 확정 결정이다. 비용·지연이 문제라면 `effort` 로 조정하고 그 사실을 summary 에 적어라.
- 실패를 통과시키려고 어설션을 느슨하게 만들거나 `try/except` 로 감싸지 마라. 이유: 이 step 의 가치는 실호출에서만 드러나는 결함을 잡는 데 있다. 못 고치면 `error` 로 기록하는 것이 정답이다.
- 안전장치(consent·minimize·mandate·registry)·라우팅·웨이브 계산 로직을 건드리지 마라. 이유: 이 step 의 교정 범위는 LLM 호출 파라미터와 프롬프트뿐이다. 안전장치는 ADR-006·013 이 결정론적 코드로 못박은 영역이다.
- `.env` 를 커밋하거나 API 키를 코드·테스트·로그·summary 에 남기지 마라.
- `web/` 을 수정하지 마라. 이유: 이 task 에서 web 변경은 step 2·3 의 범위이며, 이 step 은 서버 검증 전용이다.
- 기존 테스트를 깨뜨리지 마라.
