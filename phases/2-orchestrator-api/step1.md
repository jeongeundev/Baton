# Step 1: session

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — 「상태 관리」절
- `/docs/adr/README.md` — ADR-005(SQLite + SSE), ADR-004
- `/docs/PRD.md` — 「심사 제약」의 "세션당 LLM 호출 제한", 「MVP 제외 사항」의 고정 테스트 계정
- `server/orchestrator/db.py` — 단일 스키마. 테이블은 여기서만 정의된다
- `server/orchestrator/audit.py` — 이벤트 type 상수와 `record()`
- `server/orchestrator/profile.py` — 직전 step 에서 `holder` 를 추가한 상태다. 반드시 현재 내용을 읽어라
- `server/orchestrator/diagnosis.py` — `diagnose()` 의 Work 생성 지점
- `server/tests/conftest.py` — 모든 테스트가 tmp DB 에서 시작한다
- `server/tests/test_profile.py`, `server/tests/test_diagnosis.py`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 배경

지금까지 `session_id` 는 테스트가 임의로 만든 문자열이었다(`"s-1"`). 실제 API 가 붙으면 세션은
실물이 되어야 한다 — 심사위원이 여러 명 동시에 접속해도 서로의 Work·감사 로그·동의가 섞이지
않아야 하고(모든 조회가 `session_id` 로 격리되어 있다), 세션당 LLM 호출에 상한이 필요하다
(PRD 심사 제약 — 배포 URL 이 심사 기간 내내 살아 있어야 한다).

## 작업

### 1. `server/orchestrator/db.py` — `sessions` 테이블

기존 `SCHEMA` 문자열에 테이블을 추가한다. 최소 컬럼: `id`(PK), `created_at`, `llm_calls`(기본 0).
`init_db()` 는 여러 번 호출해도 안전해야 한다는 기존 성질을 유지하라(`CREATE TABLE IF NOT EXISTS`).

### 2. `server/orchestrator/session.py` (신규)

세션의 생애를 한 곳에서 관리한다. 인터페이스:

```python
@dataclass(frozen=True)
class Session:
    id: str
    created_at: str
    llm_calls: int


class SessionError(Exception):
    """code: not_found | llm_limit_exceeded"""


LLM_CALL_LIMIT: int  # 세션당 brain 호출 상한. 값은 재량이되 근거를 주석에 적어라


async def start_session(
    *, base_url: str, http_client: httpx.AsyncClient, authorization_code: str | None = None
) -> Session: ...

def get_session(session_id: str) -> Session | None: ...
def require_session(session_id: str) -> Session: ...      # 없으면 SessionError("not_found")
def consume_llm_call(session_id: str) -> int: ...          # 증가시키고 남은 수 반환, 초과면 SessionError
```

`start_session()` 이 하는 일은 순서대로:
1. `session_id` 발급 (uuid4)
2. `profile.fetch_profile(...)` 로 마이데이터 수신 → `profile.save_profile(...)`
3. `sessions` 행 생성
4. `audit.record(type=SESSION_STARTED)` — **값이 아니라 사실만** 남긴다(무엇을 받았는지는 필드명
   목록으로 충분하다. 이름·주소·주민등록번호를 감사 로그에 적지 마라)

프로필 수신이 실패하면(`MydataError`) 세션 행을 만들지 말고 그대로 올려라. 프로필 없는 세션은
진단할 수 없고, 사용자는 연동됐다고 믿게 된다.

**인가코드**: `server/mydata` 의 상수를 import 하지 마라 (ADR-004). orchestrator 쪽 설정으로 둔다 —
환경변수(예: `BATON_MYDATA_AUTH_CODE`)와 기본값 상수를 `session.py` 또는 `profile.py` 에 선언하고,
"모의 동의 화면이 발급한 인가코드에 해당한다"는 주석을 붙여라. 인자로 넘어온 값이 있으면 그것을 쓴다.

### 3. `server/orchestrator/audit.py` — `SESSION_STARTED` 상수 추가

기존 상수들과 같은 자리에 같은 형식으로 추가한다.

### 4. 진단 멱등 (지난 리뷰 M3)

현재 `diagnose()` 를 두 번 호출하면 **진단 Work 가 두 개 생긴다**. API 가 붙으면 화면 새로고침만으로
재진입이 일어나므로 실제 버그가 된다.

`diagnose(session_id)` 가 그 세션의 기존 `WorkKind.DIAGNOSIS` Work 를 먼저 찾고, 있으면 **재계산 없이**
그 Work 와 저장된 카드(`work.detail`)로 `DiagnosisResult` 를 만들어 반환하도록 고쳐라. 이때 새 Work 를
만들지 않고 `DIAGNOSED` 감사도 다시 기록하지 않는다 — 같은 사실이 두 번 기록되면 활동 패널이 사실과
달라진다.

프로필이 없을 때 `ValueError` 를 올리는 기존 동작은 유지하라.

### 5. 테스트 (TDD — 먼저 작성한다)

새 파일 `server/tests/test_session.py`:
- 세션 개시가 프로필을 저장하고 `sessions` 행과 `SESSION_STARTED` 이벤트를 남긴다
- 감사 이벤트 detail 에 신원 **값**이 없다 (이름·주민등록번호 문자열 검색으로 증명하라)
- 마이데이터 실패 시 세션 행이 생기지 않는다
- 두 세션의 Work·감사가 서로 보이지 않는다 (격리 증명)
- `consume_llm_call` 이 상한에서 `SessionError("llm_limit_exceeded")` 를 낸다
- 잘못된 인가코드로는 세션이 열리지 않는다

`server/tests/test_diagnosis.py` 에 추가:
- `diagnose()` 를 두 번 불러도 진단 Work 는 하나이고 `DIAGNOSED` 이벤트도 하나다
- 두 번째 호출의 카드가 첫 번째와 같다

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 `session.py` 의 공개 함수 시그니처, `LLM_CALL_LIMIT` 값, 인가코드 설정 이름을 담아라.

## 금지사항

- 세션 상태를 프로세스 메모리(전역 dict)에 두지 마라. 이유: ARCHITECTURE.md 는 Work·감사·프로필·
  동의·위임장·레지스트리를 SQLite 영속화로 규정한다. 세션도 이들을 묶는 키이므로 같은 자리에 둔다.
- `server/orchestrator/` 에서 `server.mydata` 를 import 하지 마라 (ADR-004).
- 신원 값(이름·생년월일·주소·연락처·주민등록번호)을 감사 로그에 넣지 마라. 이유: 감사 로그는 화면에
  그대로 나가는 스트림이다. "누가 내 어떤 정보를 받았는지"는 필드명으로 드러나고, 값은 필요 없다.
- 진단 멱등을 위해 Work 를 지우거나 상태를 되돌리지 마라. 이유: `works` 는 append 후 상태 전이 표로만
  움직이는 모델이다. 기존 것을 찾아 재사용하는 방향으로만 고쳐라.
- 기존 테스트를 깨뜨리지 마라.
