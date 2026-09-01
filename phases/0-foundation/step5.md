# Step 5: server-runner

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — **시스템 구성도**(단일 컨테이너에 orchestrator + /mydata + /agents/* 서브앱 마운트)
- `/docs/adr/README.md` — **ADR-007(배포는 단일 서버 컨테이너)**, ADR-001(A2A 프로토콜), ADR-008(이기종 에이전트)
- `/CLAUDE.md` — 명령어 섹션(`.venv/bin/python server/run.py`)
- `/server/agents/common/card.py`, `/server/agents/common/app.py` — 카드의 절대 URL 조립 방식과 서브앱 팩토리
- `/server/agents/bank_a/__init__.py`, `bank_b`, `fss_relief`, `credit_guard` — 각 에이전트의 `create_app()`
- `/server/mydata/__init__.py` — 마이데이터 서브앱 팩토리
- `/server/tests/` — 지금까지의 테스트 관례

step 1~4에서 만들어진 코드를 전부 읽고, 각 `create_app()`의 시그니처와 카드 URL 조립 규칙을 정확히 파악한 뒤 작업하라.

## 배경

ADR-007에 따라 에이전트 4종과 모의 마이데이터 서버는 **하나의 FastAPI 프로세스에 서브앱으로 마운트**되어 컨테이너 1개로 배포된다. 같은 프로세스에 있다는 것은 배포 편의일 뿐이며, **에이전트 간 통신은 실제 HTTP 위의 A2A**여야 한다. 실서비스 전환은 레지스트리의 URL 교체다.

따라서 이 step의 통합 테스트는 "함수를 직접 호출하니 되더라"가 아니라 **A2A 클라이언트가 카드를 해석하고 프로토콜로 통신한다**는 것을 증명해야 한다.

## 작업

### 1. `server/run.py` — 일괄 기동

```python
def create_root_app() -> FastAPI: ...

if __name__ == "__main__":
    # uvicorn으로 create_root_app()을 :8000에 기동
```

마운트 경로는 ARCHITECTURE의 구성도를 그대로 따른다:

| 경로 | 서브앱 |
|---|---|
| `/mydata` | 모의 마이데이터 서버 |
| `/agents/bank-a` | 은행A |
| `/agents/bank-b` | 은행B |
| `/agents/fss-relief` | 금감원 피해구제 |
| `/agents/credit-guard` | 명의보호 (규칙 기반) |

- 마운트 경로는 **하이픈**(`bank-a`), 파이썬 패키지는 **언더스코어**(`bank_a`)다. ARCHITECTURE의 표기를 따르라.
- `server/orchestrator/`는 아직 비어 있다. **orchestrator를 마운트하지 마라** — task 1에서 추가한다. 다만 나중에 루트(`/`)에 붙을 자리임을 주석 한 줄로 남겨라.
- `BATON_BASE_URL`(기본 `http://localhost:8000`)을 읽어 각 에이전트 카드의 절대 URL을 조립해 넘긴다. 환경변수 읽기는 `run.py`에서 하고, 각 에이전트 모듈이 직접 읽게 하지 마라.
- `.env` 로딩은 `python-dotenv`로 하되, `.env`가 없어도 기동되어야 한다.
- **`ANTHROPIC_API_KEY`가 없어도 기동에 성공해야 한다.** 키가 필요한 것은 LLM 스킬 실행 시점뿐이다 (step 2의 lazy 초기화 규칙).

### 2. 헬스 체크

루트 앱에 `GET /health`를 하나 둔다. 반환 내용은 상태와 마운트된 서브앱 목록 정도로 최소화하라. 이유: 배포 플랫폼의 헬스 체크와 심사 기간 상시 가동 확인(PRD 심사 제약: sleep/cold start 금지)에 필요하다. 그 외의 운영용 엔드포인트는 만들지 마라.

### 3. 통합 테스트 — `server/tests/test_run.py`

증명해야 할 것:

1. **4개 에이전트 전부** 마운트 경로에서 Agent Card가 조회되고, 각 카드의 `url`이 마운트 경로를 포함한 절대 URL이다
2. **A2A 클라이언트로 실제 통신**한다 — `ClientFactory`(또는 `create_client`)로 카드를 해석해 `message/send`를 보내고 구조화 응답을 받는다. 최소 1건은 **실제 HTTP 포트를 띄워** 통신하라 (uvicorn을 테스트 픽스처로 백그라운드 기동 후 종료). 이유: ADR-001의 "실제 산업 표준으로 통신한다"는 주장을 함수 직접 호출로는 증명할 수 없다
3. `/mydata` 서브앱이 마운트되어 응답한다
4. `ANTHROPIC_API_KEY`가 없는 환경에서도 `create_root_app()`이 성공한다
5. `/health`가 200을 반환한다

포트를 띄우는 테스트는 고정 포트를 쓰지 말고 **빈 포트를 잡아** 쓰고, 테스트 종료 시 반드시 정리하라. 이유: 고정 포트는 로컬에서 이미 서버가 떠 있으면 충돌해 실패한다.

나머지 케이스는 `httpx.ASGITransport`로 빠르게 검증해도 된다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q                              # 전체 통과
env -u ANTHROPIC_API_KEY .venv/bin/python -m pytest -q     # 키 없이도 전체 통과
```

수동 확인(선택이 아니라 필수):

```bash
.venv/bin/python server/run.py &   # 기동
sleep 3
curl -s localhost:8000/health
curl -s localhost:8000/agents/bank-a/.well-known/agent-card.json   # 실제 카드 경로는 a2a-sdk 설정에 따름
kill %1
```

## 검증 절차

1. 위 AC 커맨드와 수동 확인을 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 마운트 경로가 ARCHITECTURE 구성도와 일치하는가?
   - A2A 통신이 실제 HTTP로 이뤄지는 테스트가 있는가 (ADR-001)?
   - orchestrator를 마운트하지 않았는가 (task 1 소관)?
   - `server/run.py`가 `server/agents/*`·`server/mydata/`의 데이터 파일을 직접 읽지 않는가 (ADR-004)?
   - 키 없이 기동되는가?
3. 결과에 따라 `phases/0-foundation/index.json`의 step 5를 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"` (task 1이 쓸 수 있도록 **마운트 경로 목록과 카드 URL 형식**을 요약에 포함하라)
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `server/orchestrator/`에 코드를 만들거나 마운트하지 마라. 이유: task 1(`1-orchestrator`) 소관이며, 지금 만들면 안전장치 설계 없이 API 표면이 굳는다.
- 에이전트끼리 함수를 직접 호출하는 지름길을 만들지 마라. 이유: A2A 프로토콜 통신이 이 프로젝트의 핵심 주장이다 (ADR-001).
- `run.py`에서 에이전트나 마이데이터의 데이터 파일을 직접 읽지 마라 (ADR-004, CLAUDE.md CRITICAL).
- 고정 포트로 테스트하지 마라. 빈 포트를 잡아 쓰고 정리하라.
- `/health` 외의 운영·디버그용 엔드포인트를 추가하지 마라. 이유: 요청되지 않은 표면이다.
- `ANTHROPIC_API_KEY`를 기동 필수 조건으로 만들지 마라. 이유: 키 없는 환경에서 이후 step과 CI가 전부 막힌다.
- 기존 테스트를 깨뜨리지 마라.
