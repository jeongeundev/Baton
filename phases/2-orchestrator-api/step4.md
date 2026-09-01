# Step 4: user-api

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — `orchestrator/main.py` 의 역할, 「데이터 흐름 (3역할 루프)」
- `/docs/adr/README.md` — ADR-006(동의·위임장 코드 강제), ADR-011, ADR-012(데모 고지)
- `/docs/PRD.md` — 「심사자 여정」 1~7, 「핵심 기능」 3·5
- `server/run.py` — 서브앱 마운트 방식. **이 step 에서는 마운트하지 않는다**(step 9 소관)
- `server/orchestrator/` 전부 — 특히 `session.py`·`consent.py`·`mandate.py`·`work.py`·`audit.py`·
  `routing.py`·`diagnosis.py`·`profile.py`·`claim.py`
- `server/mydata/server.py` — 이 저장소의 FastAPI 작성 관례(라우트 선언·에러 응답 형식)
- `server/tests/test_server.py` — FastAPI 앱을 `httpx.ASGITransport` 로 테스트하는 기존 방식

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

### `server/orchestrator/main.py` (신규) — 사용자 API

`create_orchestrator_app() -> FastAPI` 를 노출한다. lifespan 에서 `init_db()` 와 공용
`httpx.AsyncClient` 를 준비하고 종료 시 닫아라.

엔드포인트(경로·이름은 재량, 아래 능력은 필수):

**세션·검진**
- 세션 개시 → `session.start_session()`. 응답: `session_id` + 마스킹 프로필 + 데모 고지 문구
- 세션 조회 → 마스킹 프로필·LLM 잔여 호출 수
- 진단 실행(멱등) → `diagnosis.diagnose()`. 진단 카드와 Work 반환
- 진단 조회

**착수 동의 (승인 ①)**
- 동의 카드 조회 → `routing.select_agents()` + `consent.build_consent_scope()` + 제외된 에이전트와
  사유 + `claim.FRAUD_TYPES` 선택지. 화면에 보이는 것과 실제로 나갈 것이 같은 데이터여야 한다
- 동의 승인 → 요청 본문은 `fraud_type` 하나. **scope 를 클라이언트에서 받지 마라** — 서버가 다시
  선별해 만든 scope 로만 `consent.grant_consent()` 를 호출한다
- 동의 철회

**위임장 (승인 ②)**
- 위임장 발급 → `mandate.issue_mandate(grants=...)`. grants 는 **활성 동의의 scope 에서 나온다**
  (아래 참조). 응답에 만료 시각과 허가 목록을 담아 위임장 카드가 그대로 쓰게 하라
- 위임장 철회

**보드·인박스·기록**
- Work 목록 (`work.list_works`) — 상태 라벨은 `STATUS_LABELS` 에서 온다. 프론트가 라벨을 다시 적지
  않도록 서버가 함께 준다
- 인박스 — 지금 사용자의 판단이 필요한 항목만: 동의 대기 / 위임장 대기 / 경찰 접수번호 입력 /
  시한 Work. 판단이 필요 없는 것은 넣지 마라 (PRD 핵심 기능 5)
- 감사 이벤트 목록 (`audit.list_events(since_id=...)`)
- 메타 — 데모 고지 배너 문구, 사기 유형 목록

**경찰 신고**
- 사건접수번호 입력 → 그 세션의 경찰 신고 Work 를 접수됨으로 넘긴다

### 동의 scope 에 grants 를 함께 담는다

지금 `consent.build_consent_scope()` 는 `agents`·`fields` 만 만든다. 위임장 발급 시점에 다시
`select_agents()` 를 부르면 라우팅이 두 번 기록된다. `build_consent_scope()` 가 `grants`
(`{agent_id: [skill_id]}`)도 함께 만들게 하고, 위임장은 **활성 동의의 scope 에서 grants 를 읽어**
발급하라. 동의한 범위와 위임된 행위가 같은 데이터에서 나온다는 성질이 생긴다 (ADR-006).

`consent.require_consent` 등 기존 동작은 건드리지 마라.

### 경찰 신고 Work

`work.WorkKind` 에 신고용 kind 를 하나 추가하고 `INITIAL_STATUS` 에 시작 상태를 매핑한다
(`IN_PROGRESS` 로 시작해 접수번호를 받으면 `FILED`). `ALLOWED_TRANSITIONS` 는 상태 기준이므로
바꿀 필요가 없다 — 확인하고, 정말 필요할 때만 최소로 고쳐라.

이 Work 는 착수 시점에 만들어져 보드에 "경찰 신고(112) — 접수번호 입력 필요"로 떠 있어야 한다.
경찰은 A2A 대상이 아니라 흐름의 한 단계다 (PRD).

### 알 수 없는 situation (지난 리뷰 L5)

`routing.select_agents()` 는 알 수 없는 `situation` 에 `KeyError` 를 낸다 — API 경계에서 500 이 된다.
`routing` 이 명시적 예외를 내고 API 가 **400 + 사유**로 변환하게 하라.

### 오류 응답 규칙

`ConsentError`·`MandateError`·`SessionError`·`InvalidTransition`·`MydataError` 는 500 이 아니라
**해당하는 4xx + 사유 코드**로 나가야 한다. 안전장치가 막았다는 사실이 화면에 보여야 하고
(그것이 이 제품의 주장이다), 스택 트레이스나 내부 경로가 응답에 실려서는 안 된다.

### CORS

web 은 Vercel 에서 별도 오리진으로 호출한다. 허용 오리진을 **환경변수로** 받아라(기본값은 로컬
개발 주소). `allow_origins=["*"]` 로 열지 마라.

### 테스트 (TDD — 먼저 작성한다)

새 파일 `server/tests/test_user_api.py`. `httpx.ASGITransport` 로 앱을 직접 호출한다(실제 포트 불필요).
마이데이터는 실제 마운트된 모의 서버를 쓰고, LLM 은 호출하지 않는다(이 step 에는 LLM 경로가 없다).

- 세션 개시 → 진단 → 동의 카드 → 동의 → 위임장 발급까지의 정상 경로
- 동의 없이 위임장을 발급하려 하면 4xx
- **클라이언트가 보낸 scope 는 무시된다** — 동의 요청 본문에 넓은 scope 를 실어 보내도 저장된 scope 는
  서버가 만든 것과 같다 (공격 테스트)
- 다른 세션의 Work·감사·진단을 조회할 수 없다 (세션 격리)
- 없는 세션 → 404, 알 수 없는 situation → 400
- 인박스에 판단이 필요한 항목만 들어 있다
- 모든 응답 경로에서 주민등록번호가 나가지 않는다
- 데모 고지 문구가 메타에 있다 (ADR-012)

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가? (API 는 `orchestrator/main.py`)
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 **엔드포인트 경로와 메서드 목록**, 응답 필드의 대략, 추가한 WorkKind 이름을 담아라 —
다음 step 들과 web(task 3·4)이 이 계약 위에서 작업한다.

## 금지사항

- 위임 실행(`dispatch_all`)을 이 step 에서 붙이지 마라. 이유: 긴 작업의 실행 모델은 다음 step 의
  주제이며, 여기서 동기 호출로 붙이면 다시 뜯어내야 한다.
- 클라이언트가 보낸 동의 scope·grants·session_id 소유권을 신뢰하지 마라. 이유: 동의와 위임장은
  결정론적 게이트다. 입력으로 넓힐 수 있으면 게이트가 아니다.
- 안전장치의 거부를 500 으로 흘리지 마라. 이유: 막았다는 사실과 사유가 화면에 보이는 것이 이 제품의
  주장이다.
- 전역 상태(모듈 레벨 dict)에 세션·라우팅 결과를 캐시하지 마라. 이유: SQLite 가 단일 진실이며,
  프로세스 메모리에 사본을 두면 두 값이 어긋난다.
- `select_agents` 가 남기는 ROUTED 기록을 억제하지 마라. 이유: 동의 카드를 보여줄 때 허브는 실제로
  라우팅을 했다. 그것이 감사 로그의 사실이다.
- 기존 테스트를 깨뜨리지 마라.
