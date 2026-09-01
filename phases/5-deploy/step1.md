# Step 1: container

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — "시스템 구성 (배포 형태 그대로)" 절
- `/docs/adr/README.md` — ADR-007(배포는 단일 서버 컨테이너 + Vercel), ADR-001(A2A 는 실제 HTTP)
- `server/run.py` — 에이전트 4종과 모의 마이데이터 서버를 한 프로세스에 마운트하는 일괄 기동 진입점
- `server/tests/test_run.py` — 마운트 경로·카드 URL·`/health` 를 검증하는 기존 테스트
- `server/pyproject.toml` — 서버 의존성 정의 (`[tool.setuptools] packages = []` 인 이유를 주석에서 확인하라)
- `pyproject.toml` (루트) — `pythonpath = ["."]` 로 `server` 패키지를 import 한다
- `.env.example`, `.gitignore`, `README.md`
- 이전 step 산출물: `server/tests/test_live_journey.py` 와 `phases/5-deploy/index.json` 의 step 0 summary

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

서버를 컨테이너 이미지 하나로 배포할 수 있게 만든다. **플랫폼 종속 설정 파일(railway.json,
render.yaml, fly.toml 등)은 만들지 않는다** — 배포 플랫폼은 아직 확정되지 않았고, 범용 Dockerfile
하나로 어디든 올릴 수 있어야 한다는 것이 이 task 의 결정이다.

### 1. 루트 `Dockerfile`

- 베이스는 Python 3.13 계열 slim 이미지 (`server/pyproject.toml` 의 `requires-python = ">=3.13"`).
- 의존성은 `server/pyproject.toml` 로 설치한다. `[tool.setuptools] packages = []` 라 이 설치는
  **의존성 확보 전용**이며 `server` 패키지 자체는 소스를 복사해 `pythonpath` 로 import 된다.
  `server/run.py` 는 자기 자신이 sys.path 를 조정하므로 `python server/run.py` 로 기동된다.
- `[dev]` extra(pytest 등)는 이미지에 넣지 마라.
- 런타임에 필요한 것만 복사한다: `server/`, 루트 `pyproject.toml`. `web/`, `docs/`, `phases/`,
  `.venv/`, `.git/` 은 이미지에 들어가면 안 된다.
- 레이어 캐시가 살도록 의존성 설치와 소스 복사를 분리하라.
- 컨테이너는 `PORT` 환경변수가 있으면 그 포트로, 없으면 8000 으로 listen 한다 (아래 3번).
- `CMD` 는 `server/run.py` 를 실행한다. uvicorn 커맨드로 직접 대체하지 마라 — `run.py` 의
  `create_root_app()` 이 마운트·레지스트리 seed·lifespan 연결을 담당한다.

### 2. `.dockerignore`

최소한 `web/`, `node_modules/`, `.venv/`, `.git/`, `docs/`, `phases/`, `scripts/`, `.pytest_cache/`,
`__pycache__/`, `server/data/`, `.env` 를 제외한다. `server/data/` 는 로컬 SQLite 라 이미지에
들어가면 남의 감사 로그를 담은 채 배포된다.

### 3. `server/run.py` — `PORT` 환경변수 대응

현재 `PORT = 8000` 상수를 그대로 uvicorn 에 넘긴다. 대부분의 컨테이너 플랫폼은 `PORT` 를 주입하고
그 포트로만 트래픽을 보내므로, 주입된 값을 쓰도록 고쳐라. **변경은 이 한 가지에 그쳐야 한다.**

- 기본값 8000 은 유지한다 (`.env` 없는 로컬 기동이 지금처럼 동작해야 한다).
- `BATON_BASE_URL` 은 건드리지 마라. 이것은 listen 포트가 아니라 **에이전트 카드에 박히는 외부
  절대 주소**다 (ADR-001·`test_run.py` 가 검증한다). 컨테이너에서는 `PORT=8080` 이면서
  `BATON_BASE_URL=https://baton.example.com` 인 조합이 정상이다.
- `test_run.py` 가 깨지지 않는지 확인하라.

### 4. `.env.example` 갱신

현재 6개 변수가 있으나 `BATON_WEB_ORIGINS` 가 빠져 있다. `server/orchestrator/main.py` 가 이 값을
읽어 CORS `allow_origins` 를 구성하며, 기본값은 `http://localhost:3000` 이다. Vercel 에 web 을 올리면
크로스 오리진이 되므로 이 값이 없으면 **배포된 화면이 통째로 죽는다.**

`.env.example` 에 `BATON_WEB_ORIGINS` 와 `PORT` 를 추가하고, 각 변수마다 **프로덕션에서 필수인지와
누락 시 어떤 증상이 나는지**를 한 줄 주석으로 달아라. 특히:

- `BATON_ENCRYPTION_KEY` / `BATON_MANDATE_SECRET`: 미설정 시 프로세스마다 임시 값이 생성되어
  재기동하면 기존 프로필 복호화와 위임장 검증이 실패한다 → 배포에서는 필수.
- `BATON_BASE_URL`: 에이전트 카드의 절대 URL 이 여기서 조립된다. 외부 도메인과 다르면
  오케스트레이터가 자기 에이전트를 찾지 못한다.

## Acceptance Criteria

```bash
# 이미지 빌드
docker build -t baton-server .

# 기동 — 주입된 PORT 와 외부 주소가 다른, 실제 배포와 같은 조합으로 띄운다
docker run -d --name baton-smoke -p 18000:8080 \
  -e PORT=8080 -e BATON_BASE_URL=http://localhost:18000 baton-server

# 헬스 체크와 마운트 확인
curl -fsS http://localhost:18000/health

# 에이전트 카드 4종이 절대 URL 로 서빙되는지 (ADR-001)
for a in bank-a bank-b fss-relief credit-guard; do
  curl -fsS "http://localhost:18000/agents/$a/.well-known/agent-card.json" > /dev/null || echo "FAIL $a"
done

# 오케스트레이터 라우트도 살아 있는지
curl -fsS http://localhost:18000/meta

docker rm -f baton-smoke

# 기존 검증
.venv/bin/python -m pytest -q
npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다. `docker run` 후 기동까지 몇 초가 필요하므로 curl 전에 대기 로직을 넣어라.
2. 카드 응답의 `supportedInterfaces[0].url` 이 `http://localhost:18000/agents/...` 로 시작하는지 눈으로 확인한다 — `PORT` 와 `BATON_BASE_URL` 이 뒤섞이면 여기서 드러난다.
3. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 의 마운트 경로(`/mydata`, `/agents/bank-a` …)가 컨테이너에서도 그대로인가?
   - ADR-007 의 "컨테이너 1개" 형태를 유지했는가? (에이전트별 컨테이너로 쪼개지 마라)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
4. 결과에 따라 `phases/5-deploy/index.json` 의 step 1 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary"` 에 이미지 이름·기동 커맨드·추가한 환경변수를 담는다
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message"` 에 빌드/기동 로그를 적는다
   - Docker 데몬 미기동 등 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason"` 기록 후 즉시 중단

## 금지사항

- 플랫폼 종속 설정 파일(`railway.json`, `render.yaml`, `fly.toml`, `Procfile`, `docker-compose.yml`)을 만들지 마라. 이유: 배포 플랫폼이 미정이고, 이 task 의 결정은 "범용 Dockerfile 하나"다.
- `web/` 을 이미지에 넣거나 멀티스테이지로 web 을 빌드하지 마라. 이유: ADR-007 에 따라 web 은 Vercel 에 배포된다. 한 이미지에 넣으면 배포 형태가 바뀐다.
- `CMD` 에서 `uvicorn server.orchestrator.main:app` 같이 오케스트레이터만 띄우지 마라. 이유: 에이전트 4종과 모의 마이데이터 서버 마운트, 레지스트리 seed, lifespan 연결이 전부 `run.py` 의 `create_root_app()` 에 있다. 이것을 우회하면 A2A 통신이 성립하지 않는다.
- `server/run.py` 에서 `PORT` 대응 외의 것을 고치지 마라. 이유: 이 파일은 ADR-007 의 배포 형태를 코드로 표현한 곳이고, `test_run.py` 가 마운트·카드 URL·A2A 왕복을 검증하고 있다.
- 시크릿의 기본값을 Dockerfile 에 하드코딩하지 마라 (`ENV BATON_MANDATE_SECRET=...` 금지). 이유: 이미지에 박힌 서명 키는 위임장 위조를 가능하게 한다.
- 기존 테스트를 깨뜨리지 마라.
