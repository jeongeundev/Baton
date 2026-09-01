# Step 9: wiring

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — 「시스템 구성」 전체, 「데이터 흐름 (3역할 루프)」
- `/docs/adr/README.md` — **ADR-007**(단일 컨테이너 마운트), ADR-011, ADR-013
- `/docs/PRD.md` — **「심사자 여정」 1~7 전문**. 이 step 의 E2E 테스트가 그 여정이다
- `/CLAUDE.md` — "오픈소스 의존성은 라이선스를 README에 명시"
- `server/run.py` — 현재 마운트 구조. 루트("/")가 orchestrator 자리로 비어 있다
- `server/orchestrator/main.py` — 지금까지 만든 API 전부
- `server/orchestrator/registry.py` — `seed_registry()`. **지금 이 함수를 부르는 실행 경로가 없다**
- `server/tests/test_run.py` — 실제 uvicorn 을 띄워 A2A 를 왕복하는 기존 테스트
- `server/pyproject.toml`, `web/package.json` — 라이선스를 적을 의존성 목록

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

### 1. `server/run.py` — orchestrator 를 루트에 마운트

- 마운트 **순서에 주의하라**: `/mydata`·`/agents/*` 를 먼저 붙이고 orchestrator 를 마지막에 붙여야
  한다. 루트 마운트는 모든 경로에 매칭된다
- **함정**: Starlette 은 마운트된 서브앱의 lifespan 을 자동으로 실행하지 않는다. orchestrator 의
  lifespan 에서 준비하기로 한 것들(DB 초기화, 공용 `httpx.AsyncClient`)이 실제로 실행되는지
  **테스트로 확인하라**. 필요하면 루트 앱의 lifespan 에서 명시적으로 연결하거나, 라우터를 직접
  include 하는 방식으로 바꿔라 — 어느 쪽이든 "서버를 띄우면 API 가 동작한다"가 증명돼야 한다
- **seed 등록**: 기동 시 `seed_registry()` 로 bank-a·bank-b·fss-relief 를 전역 등록한다.
  `register_agent` 는 카드 URL 로 실제 HTTP 요청을 하는데 기동 중에는 외부 포트가 아직 없다 —
  `httpx.ASGITransport` 로 자기 앱에 직접 요청하면 된다. **credit-guard 는 등록하지 마라**
  (심사자 몫이다 — ADR-008)
- `/health` 의 마운트 목록에 orchestrator 를 반영하라
- 환경변수는 지금까지처럼 `run.py` 에서만 읽는다

### 2. 심사자 여정 E2E 테스트

`server/tests/test_journey.py`(신규). PRD 「심사자 여정」을 **한 테스트 안에서 순서대로** 밟는다.
에이전트는 실제 마운트된 것을 쓰고 LLM 만 mock 한다 (`ANTHROPIC_API_KEY` 없이 통과해야 한다).

1. 기업 모드: credit-guard 의 Agent Card URL 등록 → 통과. 미인증 URL 은 사유와 함께 거부
2. 사용자 모드: 세션 개시(마이데이터 수신) → 진단 카드에 "오늘 14:02 · 498만원" 이 나온다
3. 착수 동의 카드에 **credit-guard 가 포함돼 있다**(1번 등록의 효과) → 동의 승인
4. 위임 실행 → 은행A·금감원·명의보호가 같은 웨이브에서 동시에, 은행B 는 은행A 접수번호를 받아 뒤이어
5. 위임장 승인 → 접수번호 회수 → 시한 Work(T1, 3영업일) 생성
6. 대응 플랜에 완료 항목과 남은 항목이 있다
7. 기업 모드: 요청함에 신청이 도착해 있고(전달된 필드 경로만, 값 없음), [접수 확인] 이 사용자 Work
   상태를 갱신한다 — 루프가 닫힌다

추가로 **등록하지 않은 경우**도 확인하라: credit-guard 없이 같은 여정을 밟으면 동의 카드와 대응
항목에서 그 기관이 빠지고 사유가 `not_registered` 다. 등록의 효과가 눈에 보인다는 ADR-008 의 증명이다.

### 3. 루트 `README.md` (신규)

CLAUDE.md 의 규칙("오픈소스 의존성은 라이선스를 README에 명시 — 공모전 표절 규정 대응")을 충족한다.

- 프로젝트 소개 3~5줄 + **데모 고지**("데모 서비스 — 실제 피해 시 112·1332", ADR-012)
- 로컬 실행 방법 (서버·web·테스트 커맨드)
- **오픈소스 의존성 라이선스 표**: `server/pyproject.toml` 과 `web/package.json` 의 직접 의존성을
  빠짐없이 적는다. 각 행은 [패키지 | 용도 | 라이선스]. 라이선스는 **추측하지 말고 확인하라**
  (`pip show`·`npm view <pkg> license`·패키지 저장소). 확인하지 못한 것은 빈칸으로 두지 말고
  "확인 필요"로 표시하라 — 이 저장소는 `docs/PROCESS.md` 이래 "확인한 것과 못 한 것을 구분해 적는다"를
  규칙으로 삼는다
- 문서 안내: PRD·ARCHITECTURE·ADR·PROCESS 로 가는 링크

### 4. 전체 확인

`.venv/bin/python server/run.py` 로 실제 기동해 `/health` 와 API 하나를 눌러보고, 기동 로그에 예외가
없는지 확인하라 (`ANTHROPIC_API_KEY` 없이도 기동돼야 한다).

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

그리고 실제 기동 확인:

```bash
.venv/bin/python server/run.py &
sleep 3
curl -s localhost:8000/health
kill %1
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 「시스템 구성」의 마운트 구조와 일치하는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 마운트 구조, seed 방식, E2E 테스트 파일명, README 에 적은 의존성 수를 담아라 —
task 3(web 사용자)이 이 API 계약 위에서 시작한다.

## 금지사항

- credit-guard 를 seed 에 넣지 마라. 이유: 심사자가 직접 등록하는 것이 ADR-008·PRD 여정 1번의 핵심이며,
  미리 등록돼 있으면 등록 화면이 장식이 된다.
- E2E 테스트에서 내부 함수를 직접 불러 단계를 건너뛰지 마라. 이유: 심사자가 실제로 밟는 경로(HTTP)를
  증명하는 것이 이 테스트의 목적이다. 우회 인자를 만들면 증명이 사라진다.
- 라이선스를 추측해서 적지 마라. 이유: 공모전 표절 규정 대응 문서다. 틀린 라이선스 표기는 없는 것보다
  나쁘다.
- web 코드를 이 step 에서 만들지 마라. 이유: task 3·4 의 범위다.
- 기존 테스트를 깨뜨리지 마라.
