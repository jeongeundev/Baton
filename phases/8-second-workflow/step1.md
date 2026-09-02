# Step 1: diagnosis-cards

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/AGENT_NETWORK_DESIGN.md` — `diagnosis.py` 행: "등록된 workflow 의 `trigger` 순회 → **카드 목록**"
- `/docs/UI_GUIDE.md`
- `server/orchestrator/diagnosis.py` — 이 step 이 고칠 파일
- `server/orchestrator/workflows/__init__.py` — 직전 step 이 `Choice`·`UserTask`·자동 발견을 넣었다
- `server/orchestrator/workflows/fraud_emergency.py` — `detect_fraud_transfer` 와 `_card`
- `server/orchestrator/main.py` 의 `run_diagnosis`·`get_diagnosis`·`_payload_paths`
- `server/orchestrator/work.py` — `WorkKind.DIAGNOSIS`, `Work.workflow_id`
- `server/orchestrator/audit.py` 의 `DIAGNOSED`
- `web/src/components/DiagnosisCard.tsx`, `web/src/components/SessionWorkspace.tsx`
- `web/src/types/api.ts` 의 `DiagnosisResponse`
- `server/tests/test_diagnosis.py`, `server/tests/test_journey.py`, `server/tests/test_web_contract.py`

직전 step 에서 `PayloadContext` 가 `(session_id, profile, diagnosis, choice)` 로 바뀌었고 workflow 가
`Choice`·`UserTask` 를 선언하게 되었다. 그 코드를 먼저 읽어라.

## 배경

`diagnosis.py` 에 두 가지 문제가 있다.

**첫째, 허브가 fraud 모듈의 private 함수를 쓴다.** 지금 `from ...fraud_emergency import (WITHDRAWAL,
_card, detect_fraud_transfer, format_krw, mask_counterparty)` 로 가져다가, 어떤 trigger 도 성립하지
않을 때 **fraud 형식의 빈 카드**("이상거래 없음")를 허브가 직접 만든다. 허브가 사기 진단 카드의
모양을 알고 있다는 뜻이다.

**둘째, 카드를 하나만 고른다.** `next(...)` 로 첫 매칭 workflow 만 쓰고 DIAGNOSIS Work 도 세션당
1개다. 곧 추가될 계좌이동 workflow 는 같은 프로필에서 동시에 성립하므로, 지금 구조에서는 **등록
순서가 결과를 좌우한다.** 설계 문서는 처음부터 "trigger 순회 → 카드 목록"이라고 적어놨다.

이 step 은 진단을 **workflow 중립**으로 만든다. 허브는 등록된 workflow 를 전부 돌려보고 성립한
카드를 모아 돌려줄 뿐, 카드 안이 어떻게 생겼는지 모른다.

## 작업

### 1. 카드의 공통 계약

모든 workflow 의 trigger 는 성립할 때 아래 4개 키를 **반드시** 포함한 dict 를 돌려준다. 그 밖의 키는
workflow 자유다.

```
workflow_id : str    # 허브가 채운다. trigger 가 넣을 필요 없다.
title       : str    # 카드 제목 (예: "⚠ 이상거래 의심")
summary     : str    # 한 줄 요약
actionable  : bool   # 지금 사용자가 조치할 일이 있는가
```

- `fraud_emergency` 의 기존 카드 키(`transaction`·`signals`·`baseline`·`confidence`·`suspicious`)는
  **그대로 둔다.** 기존 `suspicious` 를 없애지 말고 `actionable` 을 추가하는 방향으로 가라.
  이유: payload builder 와 web 의 사기 상세 UI 가 그 키들을 읽고 있고, 이 step 은 카드를 재구성하는
  step 이 아니다.
- `title` 과 `summary` 는 fraud 카드의 기존 `summary` 문자열에서 자연스럽게 파생시켜라.

### 2. `server/orchestrator/diagnosis.py` — workflow 중립으로

`fraud_emergency` 에서 오는 import 를 **전부** 없앤다. 허브는 어떤 workflow 모듈도 직접 import 하지
않는다.

```python
@dataclass(frozen=True)
class DiagnosedCard:
    card: dict
    work: Work | None


def diagnose(session_id: str) -> list[DiagnosedCard]:
    """등록된 모든 workflow 의 trigger 를 돌려 성립한 카드를 모은다."""
```

- `workflows.all_workflows()` 를 순회해 각 `workflow.trigger(stored)` 를 호출한다. `None` 이면 그
  workflow 는 카드가 없다 — **허브가 대신 빈 카드를 만들지 마라.**
- 성립한 카드에 `workflow_id` 를 채우고, `actionable` 이 참인 카드마다 DIAGNOSIS Work 를 만든다
  (`workflow_id` 를 Work 에 넣는다).
- **멱등성**: 이미 그 workflow 의 DIAGNOSIS Work 가 있으면 새로 만들지 않고 저장된 detail 을 쓴다.
  현재 코드가 세션 단위로 하던 재진입 보호를 **workflow 단위**로 옮기는 것이다.
- 순서는 `all_workflows()` 순서를 따른다(직전 step 에서 모듈 이름 정렬로 결정론적이다).
- 감사 기록은 **카드마다 한 건** 남긴다. 지금 `audit.DIAGNOSED` 의 detail 은 fraud 카드의 키
  (`confidence`·`signals`·`baseline.reviewed_count`)를 읽고 있다 — 공통 4개 키만 읽도록 바꿔라.
  이유: 허브의 감사 코드가 카드 내부 모양을 알면 안 된다.
- 어떤 카드도 성립하지 않으면 빈 리스트를 돌려준다. 예외를 던지지 마라.

### 3. `server/orchestrator/main.py`

- `POST /sessions/{id}/diagnosis` 와 `GET /sessions/{id}/diagnosis` 의 응답을
  `{"cards": [{"card": ..., "work": ...}, ...]}` 로 바꾼다.
- `GET` 이 카드가 없을 때 404 `diagnosis_not_found` 를 내던 동작은 유지한다. 이유: web 이 그 코드를
  보고 `POST` 로 진단을 실행한다(`SessionWorkspace.tsx`).
- `_payload_paths` 가 찾는 DIAGNOSIS Work 는 **그 workflow 의 것**이어야 한다. 직전 step 에서 이미
  그렇게 고쳤다면 그대로 두고, 세션에서 첫 DIAGNOSIS Work 를 집는 코드가 남아 있으면 고쳐라.

### 4. web — 카드 목록

- `web/src/types/api.ts`: `DiagnosisResponse` 를 카드 목록 형태로 바꾸고, 카드 공통 4개 키를 가진
  타입과 사기 상세 키를 가진 타입을 구분하라.
- `web/src/components/DiagnosisCard.tsx`: 카드 **한 장**을 그리는 책임은 유지하고,
  `workflow_id === "fraud_emergency"` 일 때만 신호·기준선·거래 상세를 그린다. 그 밖의
  workflow 는 공통 4개 키(제목·요약)만 그린다.
  이유: 화면은 업무마다 다르게 보여도 된다. 금지된 것은 **허브**가 업무를 아는 것이다.
- `web/src/components/SessionWorkspace.tsx`: 카드가 여러 장이면 목록으로 그리고, 사용자가 고른
  카드의 `workflow_id` 로 동의 카드를 불러온다(`getConsentCard(sessionId, workflowId)`).
  카드가 한 장이면 지금처럼 곧바로 그 카드의 동의 흐름으로 이어져야 한다 — 클릭을 하나 더
  요구하지 마라. 이유: 골든타임 시나리오에서 단계를 늘리면 안 된다.
- 카드가 0장일 때의 화면을 만들어라(처리할 일이 없다는 안내). 지금은 "이상거래 없음" 카드가 그
  역할을 하고 있었다.

### 5. 픽스처 재생성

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

추가로 아래가 비어야 한다 — 허브가 workflow 모듈을 직접 import 하지 않는다는 증명이다.

```bash
grep -rn "fraud_emergency" server/orchestrator/ | grep -v "^server/orchestrator/workflows/fraud_emergency.py"
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md 비협상 규칙(금융 상세 mock 은 `server/agents/*`, 마이데이터는 `server/mydata/`)을
     위반하지 않았는가?
3. 결과에 따라 `phases/8-second-workflow/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `account_transfer` workflow 를 만들지 마라. 이유: 이 step 은 진단을 중립으로 만들 뿐이다. 두 번째
  workflow 는 step 3 이 만든다. 카드가 한 장뿐인 상태에서 목록 구조가 성립하는 것을 먼저 확인한다.
- 허브에서 workflow 모듈을 import 하지 마라(`server/orchestrator/workflows/` 패키지 자체는 제외).
  이유: 이 task 의 성공 기준인 diff 0 이 그 순간 깨진다.
- 사기 카드의 기존 키를 삭제하거나 `detail` 안으로 옮기지 마라. 이유: payload builder 4개와 web
  상세 UI 가 그 키를 읽고 있고, 재구성은 이 step 의 목적이 아니다.
- `web/src/fixtures/*.json` 을 손으로 편집하지 마라. 이유: 픽스처는 서버 응답의 사본이다.
  재생성 커맨드를 써라.
- 기존 테스트를 깨뜨리지 마라. 특히 `test_journey.py` 의 사기 여정은 카드가 목록이 된 뒤에도
  끝까지 성립해야 한다.
