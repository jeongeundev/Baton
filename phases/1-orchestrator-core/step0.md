# Step 0: audit-store

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙
- `/docs/ARCHITECTURE.md` — `server/orchestrator/` 디렉토리 구조와 「상태 관리」 절
- `/docs/adr/README.md` — ADR-005(감사 로그는 SQLite 단일 파일 + SSE), ADR-011
- `/server/agents/common/executor.py` — 기존 코드의 주석 밀도·네이밍·타입힌트 스타일 (이 톤에 맞춰 쓴다)
- `/server/tests/test_executor.py` — 기존 테스트 스타일
- `/pyproject.toml` — 루트 pytest 설정(`pythonpath=["."]`, `asyncio_mode="auto"`)

이 step 은 orchestrator 의 첫 코드다. 이후 모든 step(work·profile·diagnosis·registry·guards·dispatch)이 여기서 만든 DB 커넥션과 감사 기록을 쓴다.

## 작업

### 1) `server/orchestrator/db.py` — SQLite 커넥션과 스키마

이 프로젝트의 SQLite 스키마는 **이 파일 한 곳에만** 둔다. 뒤 step 이 자기 테이블을 다른 파일에서 CREATE 하지 않도록, 지금 전체 스키마를 여기에 정의한다.

```python
DB_PATH_ENV = "BATON_DB_PATH"

def get_db_path() -> Path: ...          # 환경변수 우선, 기본값 server/data/baton.db. 부모 디렉토리는 만든다.
@contextmanager
def connect() -> Iterator[sqlite3.Connection]: ...   # row_factory=sqlite3.Row, PRAGMA foreign_keys=ON, 정상 종료 시 commit / 예외 시 rollback
def init_db() -> None: ...              # CREATE TABLE IF NOT EXISTS 전부. 여러 번 호출해도 안전해야 한다.
```

커넥션은 **호출마다 열고 닫는다**(`with sqlite3.connect(...)`). 전역 커넥션 + 락 조합을 만들지 마라 — 데모 트래픽에서 이득이 없고 asyncio 이벤트 루프와 스레드 경계 문제만 생긴다.

테이블 정의(컬럼명·타입 그대로 쓸 것. 시각 컬럼은 전부 ISO8601 문자열 `datetime.now().astimezone().isoformat(timespec="seconds")`, JSON 컬럼은 `json.dumps(..., ensure_ascii=False)` 문자열):

```sql
audit_events(id INTEGER PK AUTOINCREMENT, session_id TEXT NOT NULL, occurred_at TEXT NOT NULL,
             actor TEXT NOT NULL, type TEXT NOT NULL, work_id TEXT, detail TEXT NOT NULL)
  + INDEX (session_id, id)

works(id TEXT PK, session_id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
      status TEXT NOT NULL, agent_id TEXT, due_at TEXT, detail TEXT NOT NULL,
      created_at TEXT NOT NULL, updated_at TEXT NOT NULL)

profiles(session_id TEXT PK, nonce BLOB NOT NULL, ciphertext BLOB NOT NULL, created_at TEXT NOT NULL)

agents(id TEXT PK, name TEXT NOT NULL, card_url TEXT NOT NULL, rpc_url TEXT NOT NULL,
       skills TEXT NOT NULL, institution TEXT, registered_at TEXT NOT NULL, registered_by TEXT NOT NULL)

consents(id TEXT PK, session_id TEXT NOT NULL, scope TEXT NOT NULL,
         granted_at TEXT NOT NULL, revoked_at TEXT)

mandates(id TEXT PK, session_id TEXT NOT NULL, scope TEXT NOT NULL, issued_at TEXT NOT NULL,
         expires_at TEXT NOT NULL, signature TEXT NOT NULL, revoked_at TEXT)
```

`.gitignore` 에 `server/data/` 를 추가하고, `.env.example` 에 `BATON_DB_PATH=` 한 줄을 추가하라(주석으로 기본값을 적어라).

### 2) `server/orchestrator/audit.py` — append-only 감사 기록

```python
@dataclass(frozen=True)
class AuditEvent:
    id: int
    session_id: str
    occurred_at: str
    actor: str        # "user" | "hub" | "agent:<agent_id>" | "corp"
    type: str
    work_id: str | None
    detail: dict

def record(*, session_id: str, actor: str, type: str, detail: dict, work_id: str | None = None) -> AuditEvent: ...
def list_events(*, session_id: str, since_id: int = 0, limit: int = 200) -> list[AuditEvent]: ...
```

- `list_events` 는 `id > since_id` 를 오름차순으로 돌려준다. task 2 의 SSE(`GET /events`)가 이 커서를 그대로 쓴다.
- 이벤트 `type` 문자열은 모듈 상수로 선언한다(오타 방지). 이 step 에서 최소한 아래를 선언하고, 뒤 step 이 필요한 것을 추가한다:
  `MYDATA_RECEIVED`, `DIAGNOSED`, `WORK_CREATED`, `WORK_UPDATED`, `AGENT_REGISTERED`, `AGENT_REGISTRATION_REJECTED`, `ROUTED`, `CONSENT_GRANTED`, `CONSENT_REVOKED`, `CONSENT_DENIED`, `FIELD_BLOCKED`, `MANDATE_ISSUED`, `MANDATE_REVOKED`, `MANDATE_REJECTED`, `DELEGATION_STARTED`, `DELEGATION_SUCCEEDED`, `DELEGATION_FAILED`, `RELAY_STARTED`.
- **update/delete 함수를 만들지 마라.** 감사 로그는 append-only 다 (ADR-005). 수정 API 가 있으면 "누가 내 정보를 받았는지"의 증거력이 사라진다.

### 3) `server/tests/conftest.py`

`BATON_DB_PATH` 를 `tmp_path` 로 돌리고 `init_db()` 를 호출하는 **autouse fixture** 를 둔다. 테스트가 개발자의 실제 DB 파일을 건드리면 안 되고, 각 테스트는 빈 DB 에서 시작해야 한다.

기존 테스트(`server/tests/test_*.py` 13개)는 이 fixture 와 무관하게 그대로 통과해야 한다.

### 4) 테스트 — `server/tests/test_db.py`, `server/tests/test_audit.py`

최소한 다음을 증명하라:
- `init_db()` 를 두 번 호출해도 실패하지 않는다.
- `connect()` 안에서 예외가 나면 롤백된다(쓰기가 남지 않는다).
- `record()` 가 돌려준 id 가 증가하고, `detail` 의 한글·중첩 dict 가 왕복해도 그대로다.
- `list_events(since_id=...)` 커서가 이후 이벤트만 준다.
- 다른 `session_id` 의 이벤트는 섞이지 않는다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q      # 기존 161개 + 신규 테스트 전부 통과
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가? (`server/orchestrator/db.py`, `audit.py`)
   - ADR 기술 스택을 벗어나지 않았는가? (표준 라이브러리 `sqlite3` — ORM·마이그레이션 도구 도입 금지)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/1-orchestrator-core/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- SQLAlchemy·alembic 등 ORM/마이그레이션 의존성을 추가하지 마라. 이유: ADR-005 가 "의존성 없이 영속 기록"을 결정했고, 테이블 7개짜리 데모에서 순수 비용이다.
- 감사 이벤트의 update/delete 경로를 만들지 마라. 이유: append-only 가 감사 로그의 유일한 증거력이다.
- `server/run.py` 나 `server/agents/**` 를 수정하지 마라. 이유: 이 step 의 범위는 orchestrator 신규 모듈 2개다. 루트 앱 마운트는 task 2 소관이다.
- 스키마를 `db.py` 밖에서 CREATE 하지 마라. 이유: 스키마가 흩어지면 테스트 격리와 초기화 순서가 깨진다.
- 기존 테스트를 깨뜨리지 마라.
