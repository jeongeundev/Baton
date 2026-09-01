# Step 2: cross-origin

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`, `/docs/adr/README.md` — ADR-005(감사 로그 SQLite + SSE), ADR-007(배포 형태)
- `server/orchestrator/main.py` — CORS 미들웨어 구성(`WEB_ORIGINS_ENV`)과 `GET /sessions/{id}/events` SSE 라우트
- `server/run.py` — `/health` 와 마운트 목록
- `web/src/lib/api.ts` — `apiBase()` 가 `NEXT_PUBLIC_API_BASE` 를 읽는 방식
- `web/src/lib/useEvents.ts` — 프론트의 SSE 구독 방식
- `scripts/execute.py`, `scripts/test_execute.py` — 이 프로젝트의 스크립트 작성·테스트 관례
- `pyproject.toml` (루트) — `testpaths` 에 `scripts` 가 포함돼 있다
- 이전 step 산출물: 루트 `Dockerfile`, `.dockerignore`, `.env.example`, `server/run.py`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 배경

배포되면 web(Vercel)과 server(컨테이너)는 **서로 다른 오리진**이 된다. 지금까지의 모든 테스트는
같은 프로세스 안에서 ASGI 로 호출했으므로 CORS 도 SSE 도 크로스 오리진 조건에서 검증된 적이 없다.
로컬의 `:3000` ↔ `:8000` 역시 이미 크로스 오리진이므로, 배포 전에 로컬에서 증명할 수 있다.

무너지면 화면이 통째로 죽는 지점이 셋이다:

1. `BATON_WEB_ORIGINS` 누락 — CORS preflight 실패로 모든 API 호출이 막힌다.
2. `BATON_BASE_URL` 오설정 — 에이전트 카드의 절대 URL 이 외부 도메인과 달라 A2A 위임이 실패한다.
3. SSE 프록시 버퍼링 — 활동 패널이 영원히 비어 있는다.

## 작업

### `scripts/verify_deploy.py` 신규 작성

배포된(또는 로컬에 띄운) 서버를 **바깥에서** 점검하는 스크립트다. 로컬 검증과 배포 후 점검에
같은 스크립트를 쓴다.

```
python scripts/verify_deploy.py <api_base> [--origin <web_origin>]
# 예) python scripts/verify_deploy.py http://localhost:18000 --origin http://localhost:3000
# 예) python scripts/verify_deploy.py https://baton.example.com --origin https://baton.vercel.app
```

점검 항목 (각각 PASS/FAIL 한 줄로 출력하고, 하나라도 실패하면 exit code 1):

1. `GET /health` — 200 이고 `mounts` 에 `/mydata` 와 에이전트 4종 경로가 모두 있다
2. `GET /meta` — 200
3. 에이전트 카드 4종 — 각 `/agents/{id}/.well-known/agent-card.json` 이 200 이고,
   `supportedInterfaces[0].url` 의 **호스트가 `api_base` 의 호스트와 일치**한다
   (불일치 = `BATON_BASE_URL` 오설정. 배포에서 가장 흔한 실패다)
4. CORS preflight — `OPTIONS /sessions` 에 `Origin: <web_origin>` 과
   `Access-Control-Request-Method: POST` 를 실어 보내 `access-control-allow-origin` 이
   `<web_origin>` 과 일치하는지 본다
5. 실제 요청의 CORS 헤더 — `POST /sessions` 에 `Origin` 을 실어 201 과
   `access-control-allow-origin` 을 함께 확인한다
6. SSE — 4에서 만든 세션으로 `GET /sessions/{id}/events` 를 스트리밍 연결해
   **정해진 타임아웃 안에 첫 이벤트 바이트가 도착**하는지 본다 (버퍼링 탐지)

구조 요구:

- HTTP 응답을 판정하는 로직과 실제 네트워크 호출을 분리하라. 판정 로직은 `httpx.MockTransport`
  로 단위 테스트할 수 있어야 한다.
- `scripts/test_verify_deploy.py` 를 **먼저 작성하고** 통과시켜라 (CLAUDE.md 의 TDD 규칙).
  최소한 아래 3종을 덮어야 한다: 전부 정상인 응답 → 전체 PASS / 카드 URL 호스트 불일치 → 해당 항목만 FAIL
  / preflight 에 `access-control-allow-origin` 이 없음 → 해당 항목만 FAIL. 실제 네트워크를 타지 마라.
- 실패 항목에는 **원인이 되는 환경변수 이름**을 함께 출력하라 (예: `FAIL cors-preflight — BATON_WEB_ORIGINS 에 http://localhost:3000 이 포함돼 있는지 확인하라`). 이 스크립트는 배포 중 당황한 사람이 읽는다.

### 발견되는 결함 수정

크로스 오리진 조건에서 CORS·SSE 결함이 드러나면 `server/orchestrator/main.py` 에서 고쳐라.
`server/` 수정은 이 범위에 한정한다.

## Acceptance Criteria

```bash
# 1. 단위 테스트 (네트워크 없이)
.venv/bin/python -m pytest -q

# 2. 실제 크로스 오리진 구성 — 컨테이너(:18000) 와 web(:3000) 을 서로 다른 오리진으로 띄운다
docker run -d --name baton-xorigin -p 18000:8000 \
  -e BATON_BASE_URL=http://localhost:18000 \
  -e BATON_WEB_ORIGINS=http://localhost:3000 baton-server

NEXT_PUBLIC_API_BASE=http://localhost:18000 npm --prefix web run build
npm --prefix web run start &     # :3000

.venv/bin/python scripts/verify_deploy.py http://localhost:18000 --origin http://localhost:3000

# 3. 정리
docker rm -f baton-xorigin
kill %1

# 4. 기존 검증
npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다. 2번에서 **모든 항목이 PASS** 여야 한다.
2. 반증도 확인하라: `BATON_WEB_ORIGINS` 없이 컨테이너를 다시 띄우면 `cors-preflight` 항목이
   FAIL 로 잡혀야 한다. 잡히지 않으면 스크립트가 검사를 못 하고 있는 것이다.
3. 아키텍처 체크리스트를 확인한다:
   - CORS 를 `allow_origins=["*"]` 로 열어 문제를 회피하지 않았는가? (금지사항 참조)
   - ADR-005 의 SSE 전달 방식을 유지했는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
4. 결과에 따라 `phases/5-deploy/index.json` 의 step 2 를 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary"` 에 스크립트 사용법과 발견·수정한 결함을 담는다
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message"` 에 FAIL 항목과 응답 헤더를 적는다
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason"` 기록 후 즉시 중단

## 금지사항

- CORS 를 `allow_origins=["*"]` 로 바꾸지 마라. 이유: 이 서비스는 마이데이터 프로필과 위임장을 다루고 `allow_credentials=True` 로 동작한다. 와일드카드는 그 조합에서 브라우저가 거부하며, 보안 서사(ADR-006)와도 정면으로 충돌한다. 화이트리스트를 환경변수로 유지하는 것이 옳은 해법이다.
- `verify_deploy.py` 가 세션을 만드는 것 외에 서버 상태를 바꾸게 하지 마라 (위임장 발급·디스패치·에이전트 등록 금지). 이유: 이 스크립트는 배포된 프로덕션 서버에도 실행된다. 심사 중인 서버에 위임과 LLM 호출을 발생시키면 안 된다.
- `verify_deploy.py` 에서 Anthropic API 를 호출하는 경로(진단·brain·디스패치)를 건드리지 마라. 이유: 점검 한 번이 유료 호출이 되면 아무도 자주 돌리지 않는다. 실 LLM 검증은 step 0 의 `pytest -m live` 담당이다.
- `web/` 의 소스를 수정하지 마라. 이유: 이 step 은 web 을 **소비자로서 띄워 확인**할 뿐이다. `NEXT_PUBLIC_API_BASE` 는 빌드 시 주입하는 환경변수이지 코드 수정 대상이 아니다.
- 하드코딩된 `http://localhost:3000` / `http://localhost:8000` 을 스크립트에 박지 마라. 이유: 배포 후 실제 도메인으로 그대로 돌릴 수 없게 된다. 전부 인자로 받아라.
- 기존 테스트를 깨뜨리지 마라.
