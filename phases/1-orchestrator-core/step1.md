# Step 1: work

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md`
- `/docs/ARCHITECTURE.md` — orchestrator 트리의 `work.py` 줄, 「데이터 흐름」의 [실행] 단계
- `/docs/adr/README.md` — ADR-009(긴급 위임은 병렬 디스패치 + 시한 Work), ADR-005
- `/docs/PROCESS.md` — **「시한 통합표」 절 전체**(T1~T14)와 그 아래 "'즉시'·'지체 없이'로만 규정된 것" 문단. 이 step 의 사실 근거는 전부 여기 있다.
- `/docs/PRD.md` — 「심사자 여정」 6번(대응 플랜: 완료 항목 / 남은 항목)
- **이전 step 산출물**: `/server/orchestrator/db.py`, `/server/orchestrator/audit.py`, `/server/tests/conftest.py`
- `/server/agents/bank_a/agent.py` — `_file_relief_claim()` 응답의 `written_submission` 블록(이 step 이 만드는 시한 Work 가 그 값을 받는다)

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

`server/orchestrator/work.py` 하나를 만든다. Work 는 사용자 보드와 기업 요청함이 함께 보는 단일 데이터다 (ADR-011) — 별도 모델을 만들지 마라.

### 1) 상태와 종류

```python
class WorkStatus(StrEnum):
    DIAGNOSED = "diagnosed"                  # 진단됨
    IN_PROGRESS = "in_progress"              # 대응중
    AWAITING_APPROVAL = "awaiting_approval"  # 승인대기
    FILED = "filed"                          # 접수됨
    CONFIRMED = "confirmed"                  # 확인됨
    FAILED = "failed"                        # 실패

STATUS_LABELS: dict[WorkStatus, str]         # 화면 라벨(한글)은 여기 한 곳에만 둔다

class WorkKind(StrEnum):
    DIAGNOSIS = "diagnosis"      # 진단 카드에서 생긴 Work
    DELEGATION = "delegation"    # 에이전트 1곳에 대한 위임 Work
    DEADLINE = "deadline"        # 법정 시한 Work
```

`FAILED` 는 ARCHITECTURE.md 가 적은 정상 경로(진단됨→대응중→승인대기→접수됨→확인됨) 밖의 종착 상태다. 위임이 실패한 Work 를 "대응중"으로 남겨두면 화면이 사실과 달라지므로 하나 둔다. **이 step 에서 `docs/ARCHITECTURE.md` 의 `work.py` 줄에 실패 상태를 괄호로 덧붙여 문서와 코드를 맞춰라** (다른 줄은 건드리지 마라).

허용 전이 표를 모듈 상수 `ALLOWED_TRANSITIONS: dict[WorkStatus, frozenset[WorkStatus]]` 로 선언한다:

- `DIAGNOSED` → `IN_PROGRESS`, `FAILED`
- `IN_PROGRESS` → `AWAITING_APPROVAL`, `FILED`, `FAILED`
- `AWAITING_APPROVAL` → `IN_PROGRESS`, `FILED`, `FAILED`
- `FILED` → `CONFIRMED`, `FAILED`
- `CONFIRMED`, `FAILED` → (없음, 종착)

자기 자신으로의 전이도 허용하지 않는다. 표에 없는 전이는 `InvalidTransition` 예외다.

### 2) 인터페이스

```python
@dataclass(frozen=True)
class Work:
    id: str; session_id: str; kind: WorkKind; title: str; status: WorkStatus
    agent_id: str | None; due_at: str | None; detail: dict
    created_at: str; updated_at: str

def create_work(*, session_id: str, kind: WorkKind, title: str, status: WorkStatus,
                detail: dict, agent_id: str | None = None, due_at: str | None = None) -> Work: ...
def transition(work_id: str, to_status: WorkStatus, *, detail_patch: dict | None = None) -> Work: ...
def get_work(work_id: str) -> Work | None: ...
def list_works(session_id: str) -> list[Work]: ...   # created_at 오름차순
```

- id 는 `uuid4().hex`. 시각은 db.py 와 같은 ISO8601 형식.
- `create_work` 는 kind 별 허용 초기 상태를 강제한다: DIAGNOSIS→`DIAGNOSED`, DELEGATION→`IN_PROGRESS`, DEADLINE→`IN_PROGRESS`. 그 밖은 `ValueError`.
- `transition` 의 `detail_patch` 는 기존 detail 에 얕게 병합한다(덮어쓰기 아님).
- `create_work`/`transition` 은 각각 `audit.record(type=WORK_CREATED|WORK_UPDATED, work_id=...)` 를 남긴다. WORK_UPDATED 의 detail 에는 `{"from": ..., "to": ...}` 를 넣는다.

### 3) 시한 계산과 시한 Work

```python
def add_business_days(start: date, days: int) -> date: ...
```

- **초일 불산입** — 기산일 다음날부터 센다(민법 제157조 본문). 토·일은 세지 않는다.
- **공휴일은 반영하지 않는다.** 공휴일 라이브러리를 추가하지 말고, 대신 이 사실을 데이터에 드러내라(아래).

```python
@dataclass(frozen=True)
class DeadlineSpec:
    id: str; title: str; days: int; unit: str; basis: str; legal_basis: str
    required_attachment: str | None

DEADLINE_SPECS: dict[str, DeadlineSpec]   # T1 하나만 (아래 사유)

def create_deadline_work(*, session_id: str, spec_id: str, basis_date: date,
                         detail_extra: dict | None = None) -> Work: ...
```

- `DEADLINE_SPECS` 에는 **PROCESS.md 시한 통합표의 T1 만** 넣는다: "피해구제 서면 서류 제출 / 기산점=피해구제를 신청한 날 / 3 영업일 / 시행령 제3조제2항 후단 / 첨부=피해자의 신분증 사본 1부". T3(은행 간 지급정지 요청서류)는 금융회사끼리의 의무라 사용자 보드의 "남은 항목"이 아니다 — Work 로 만들지 말고, 필요하면 위임 Work 의 detail 에 참고 정보로만 남겨라.
- 만들어지는 Work 의 `due_at` 은 **`YYYY-MM-DD` 날짜 문자열**이다(다른 시각 컬럼과 달리 날짜 단위). detail 에는 최소한 `{"spec_id", "basis", "basis_date", "days", "unit", "legal_basis", "required_attachment", "holidays_considered": False}` 를 담는다.
- `holidays_considered: False` 는 화면에 그대로 노출될 값이다. 계산이 근사임을 숨기지 않는 것이 PROCESS.md 의 기조다.

### 4) 테스트 — `server/tests/test_work.py`

최소한 다음을 증명하라:
- 허용 전이는 통과하고, 표에 없는 전이(예: `FILED`→`IN_PROGRESS`, 자기 자신)는 `InvalidTransition`.
- kind 별 초기 상태 강제.
- `detail_patch` 가 기존 키를 지우지 않는다.
- `add_business_days`: 금요일 기산 +3 영업일 → 그 다음 주 수요일 / 수요일 기산 +3 → 월요일(주말 건너뜀).
- `create_deadline_work` 의 `due_at`·`detail`(특히 `holidays_considered`)·audit 이벤트.
- 다른 session 의 Work 가 `list_works` 에 섞이지 않는다.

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
   - 시한 값이 PROCESS.md 시한 통합표와 한 글자도 다르지 않은가?
3. 결과에 따라 `phases/1-orchestrator-core/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- PROCESS.md 에 없는 시한을 만들지 마라. 이유: 이 문서가 1차 자료 검증표이며, 없는 숫자를 지어내면 데모가 법적 사실을 위조하게 된다.
- "즉시"·"지체 없이"로만 규정된 항목에 일수를 붙이지 마라. 이유: 법령에 숫자 시한이 없다 (PROCESS.md 시한 통합표 아래 문단).
- `holidays` 같은 공휴일 패키지를 추가하지 마라. 이유: 심사 기간의 정확성을 보장하지 못하면서 의존성만 늘어난다. 근사임을 `holidays_considered: False` 로 드러내는 편이 정직하다.
- 시한 Work 를 `bank_a` 응답 없이 임의 시각으로 만들지 마라. 이유: 기산점은 "피해구제를 신청한 날"이며 그 날짜는 접수한 은행이 준다 (dispatch step 에서 연결된다).
- `server/agents/**`·`server/mydata/**` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
