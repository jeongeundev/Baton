# Step 0: choice-generalization

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/adr/015-agent-delegation-network.md` — 특히 마지막 문단의 "두 번째 workflow(계좌이동)를 추가해 `server/orchestrator/` 나머지 diff가 0"
- `/docs/AGENT_NETWORK_DESIGN.md` §4 "검증 기준 — 두 번째 workflow"
- `/docs/adr/006-deterministic-consent-mandate.md` — 승인 2회 원칙
- `server/orchestrator/workflows/__init__.py` — 이 step 이 고칠 타입들
- `server/orchestrator/workflows/fraud_emergency.py` — `FRAUD_TYPES`, payload builder 4개
- `server/orchestrator/main.py` — `_fraud_types`, `_payload_paths`, `_ensure_police_work`, `get_consent_card`, `grant_user_consent`
- `server/orchestrator/dispatch.py` 의 `_payload_context`
- `server/orchestrator/consent.py` 의 `build_consent_scope`
- `web/src/types/api.ts`, `web/src/lib/api.ts`, `web/src/components/ConsentCard.tsx`
- `server/tests/test_web_contract.py` — 픽스처 잠금장치. 이 step 은 픽스처를 재생성한다.

## 배경

허브(`server/orchestrator/`)가 "지금 하는 일이 보이스피싱 대응"이라는 것을 알고 있다. 그래서 다른
종류의 업무를 workflow 파일 하나로 추가할 수 없다. 이 task 의 목표는 두 번째 workflow(계좌이동)를
넣었을 때 **허브 코드의 diff 가 0**임을 증명하는 것이고, 그러려면 먼저 아래 결합을 끊어야 한다.

현재 허브에 박힌 fraud 전용 개념:

| 위치 | 결합 |
| --- | --- |
| `workflows/__init__.py` | `PayloadContext` 가 `transaction`·`fraud_type` 을 필수 필드로 선언 |
| `workflows/__init__.py` | `WORKFLOWS` 딕셔너리에 workflow 를 손으로 import·등록 |
| `main.py` `_fraud_types()` | `fraud_emergency` 에서 지역 import |
| `main.py` `_payload_paths` | DIAGNOSIS Work 를 찾아 `detail["transaction"]` 을 꺼냄 |
| `main.py` `get_consent_card` | `"prosecutor_impersonation"` 하드코딩 |
| `main.py` `grant_user_consent` | `body.fraud_type` 을 무조건 필수로 검증 |
| `main.py` `_ensure_police_work` | 동의 시 무조건 경찰 신고 Work 를 만든다 |
| `main.py` 메타 응답 | `fraud_types` 를 그대로 노출 |
| `dispatch.py` `_payload_context` | `FRAUD_TYPES` 지역 import |

이 step 은 이것을 **"workflow 가 자기 것을 선언한다"** 는 한 가지 원칙으로 정리한다. 사용자에게
무엇을 물을지도, 사용자가 직접 해야 할 일이 무엇인지도 workflow 가 선언하고 허브는 그것을 실어
나르기만 한다.

## 작업

### 1. `server/orchestrator/workflows/__init__.py` — 선언 타입 추가와 일반화

`Choice` 를 추가한다. workflow 가 동의 화면에서 사용자에게 물을 것을 선언한다.

```python
@dataclass(frozen=True)
class Choice:
    key: str                    # 예: "fraud_type" — 저장되는 scope 안의 키
    question: str               # 화면에 뜨는 질문
    options: dict[str, dict]    # {선택값: {"label": ..., 그 밖에 workflow 가 쓰는 것}}
```

`UserTask` 를 추가한다. 에이전트 위임이 아니라 **사용자가 직접 해야 하는 일**을 선언한다.

```python
@dataclass(frozen=True)
class UserTask:
    kind: str      # server/orchestrator/work.py 의 WorkKind 값
    title: str
    detail: dict
```

`WorkflowDef` 에 두 필드를 더한다. 기본값을 둬서 선언하지 않는 workflow 도 성립해야 한다.

```python
choice: Choice | None = None
user_tasks: tuple[UserTask, ...] = ()
```

`PayloadContext` 를 업무 중립으로 바꾼다.

```python
@dataclass(frozen=True)
class PayloadContext:
    session_id: str
    profile: dict
    diagnosis: dict          # 그 workflow 의 trigger 가 만든 진단 카드 전체
    choice: dict | None      # Choice.options 에서 사용자가 고른 항목. 선언 안 했으면 None
```

`WORKFLOWS` 수동 등록을 **디렉토리 자동 발견**으로 바꾼다. `workflows/` 패키지의 모듈을 순회해
`WORKFLOW` 속성을 가진 것을 모은다(`pkgutil.iter_modules` 사용). 발견한 모든 workflow 에 대해
기존처럼 `validate()` 를 돌린다.

- 이유: 두 번째 workflow 를 추가할 때 `__init__.py` 조차 수정할 필요가 없어야 diff 0 이 선명해진다.
- 순회 순서는 모듈 이름 정렬로 결정론적이어야 한다. 이유: 진단 카드 순서가 실행마다 달라지면 안 된다.
- `get()`·`all_workflows()`·`UnknownWorkflow` 의 기존 시그니처는 그대로 둔다.

### 2. `server/orchestrator/workflows/fraud_emergency.py` — 자기 것을 선언

- `FRAUD_TYPES` 상수는 이 파일 안에 그대로 둔다. 다만 `WORKFLOW.choice` 로 선언한다:
  `Choice(key="fraud_type", question=..., options=FRAUD_TYPES)`. 질문 문구는 현재
  `ConsentCard.tsx` 가 화면에 쓰고 있는 문구를 그대로 옮겨라.
- payload builder 4개(`build_relief_claim_payload`, `build_draft_payload`, `build_block_payload`,
  `build_suspend_payload`)가 `ctx.transaction` 대신 `ctx.diagnosis["transaction"]` 을,
  `ctx.fraud_type` 대신 `ctx.choice` 를 읽도록 고친다.
- 경찰 신고를 `WORKFLOW.user_tasks` 로 선언한다. 지금 `main.py:_ensure_police_work` 가 만드는
  Work 와 **같은 kind·title·detail** 이어야 한다. 기존 여정이 그대로 성립해야 한다.

### 3. `server/orchestrator/main.py` — 허브에서 fraud 지우기

- `_fraud_types()` 를 삭제한다.
- `_payload_paths(session_id, workflow, choice_value)` 로 바꾼다. 진단 카드는 그 workflow 의 것을
  찾아 쓴다(`work.WorkKind.DIAGNOSIS` 이면서 `workflow_id` 가 일치하는 Work). `choice_value` 가
  `None` 이면 `ctx.choice` 는 `None` 이다.
- `get_consent_card` 의 `"prosecutor_impersonation"` 하드코딩을 없앤다. 동의 카드는 사용자가 고르기
  **전**에 필드 목록을 보여줘야 하므로, `workflow.choice` 가 있으면 **옵션 중 아무거나 하나**로
  payload_paths 를 계산한다. 계산 결과는 필드 **경로**이고 경로는 선택값에 무관하므로 어떤 옵션을
  써도 같다 — 이 이유를 코드에 한 줄 주석으로 남겨라.
- 응답의 `fraud_types` 키를 `choice` 로 바꾼다. 값은 `{"key", "question", "options"}` 또는 `null`.
- `ConsentRequest.fraud_type: str` 을 `choice: str | None = None` 으로 바꾼다.
- `grant_user_consent` 는 `workflow.choice` 가 선언된 경우에만 값을 검증한다(없거나 옵션 밖이면
  400 `unknown_choice`). 선언이 없으면 `choice` 를 무시한다. 저장되는 scope 에는
  `{Choice.key: 선택값}` 이 아니라 **`"choice": 선택값`** 으로 넣어라 — 허브는 키 이름을 모른다.
- `_ensure_police_work` 를 `_ensure_user_tasks(session_id, workflow)` 로 바꾼다. `workflow.user_tasks`
  를 순회해 없으면 만든다. 멱등이어야 한다(같은 kind 가 이미 있으면 만들지 않는다).
- 메타 응답의 `fraud_types` 를 제거한다.

### 4. `server/orchestrator/dispatch.py`

`_payload_context` 의 지역 import 를 없앤다. 저장된 scope 의 `"choice"` 값과 workflow 의 `Choice`
선언으로 `ctx.choice` 를 만든다. 진단 카드는 그 workflow 의 DIAGNOSIS Work 에서 읽는다.

### 5. web — 계약 반영

- `web/src/types/api.ts`: `ConsentCard.fraud_types` → `choice: WorkflowChoice | null`,
  `Consent.scope` 의 `fraud_type` → `choice`, `GrantedConsent` 도 같이. 메타 타입의 `fraud_types` 제거.
- `web/src/lib/api.ts`: `grantConsent(sessionId, choice: string | null)`.
- `web/src/components/ConsentCard.tsx`: `card.fraud_types` 대신 `card.choice` 를 그린다.
  **`card.choice` 가 `null` 이면 라디오를 아예 렌더하지 않고 곧바로 동의 버튼이 활성이어야 한다.**
  이유: 선택지가 없는 workflow 가 곧 추가된다.
- 카드 골격·문구·클래스는 지금 모양을 유지한다. 이 step 은 계약만 바꾼다.

### 6. 픽스처 재생성

손으로 고치지 말고 아래로 재생성한다.

```bash
BATON_WRITE_WEB_FIXTURES=1 .venv/bin/python -m pytest server/tests/test_web_contract.py -q
```

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
npm run lint
npm run test
npm --prefix web run build
```

전부 통과해야 한다. `server/tests/test_journey.py` 와 `server/tests/test_web_contract.py` 가
통과하는 것이 이 step 의 핵심이다 — 기존 여정이 이름만 바뀐 채 그대로 성립해야 한다.

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - `server/orchestrator/` 안에 `fraud`·`FRAUD` 문자열이 남아 있는지 확인한다.
     `grep -rn "fraud" server/orchestrator/ | grep -v workflows/fraud_emergency.py` 의 결과가
     capability id(`file_relief_claim` 등 어휘)나 workflow id 문자열이 아닌 **업무 지식**을 담고
     있으면 아직 결합이 남은 것이다.
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md 비협상 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/8-second-workflow/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `account_transfer` workflow 나 새 capability 를 만들지 마라. 이유: 이 step 은 허브 일반화만 한다.
  두 번째 workflow 는 step 2~3 이 만든다.
- `fraud_type` 이라는 이름을 `server/orchestrator/` 나 web 계약(`types/api.ts`·API 응답)에 남기지
  마라. 이유: 허브가 업무 종류를 알면 이 task 의 성공 기준인 diff 0 이 성립하지 않는다.
  `workflows/fraud_emergency.py` **안에서만** `FRAUD_TYPES` 상수명을 유지한다.
- `web/src/fixtures/*.json` 을 손으로 편집하지 마라. 이유: 픽스처는 서버 응답의 사본이며 손으로
  고치는 순간 "테스트는 초록불인데 화면은 크래시"가 되돌아온다. 재생성 커맨드를 써라.
- 승인 횟수를 늘리지 마라. 이유: ADR-006 이 승인 2회로 못박았다.
- 기존 테스트를 깨뜨리지 마라.
