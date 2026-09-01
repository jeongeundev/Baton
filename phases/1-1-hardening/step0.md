# Step 0: minimize-list

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙, 특히 「범위 밖 필드 차단(minimize)은 결정론적 코드로 강제하고 테스트로 증명하라」
- `/docs/ARCHITECTURE.md` — 「핵심 원칙」의 결정론적 안전장치
- `/docs/adr/README.md` — ADR-004(데이터 이원화), ADR-005(감사 로그의 증거력), ADR-006(Scope·Audit·Reversal)
- `/docs/PROCESS.md` — 각 기관 서식의 항목 구성 (범위표의 근거)
- `/server/orchestrator/minimize.py` — 이 step 의 유일한 수정 대상
- `/server/tests/test_minimize.py` — 기존 테스트 스타일
- `/server/tests/test_guards_attacks.py` — 공격 차단 테스트 스타일. 특히 `test_injected_resident_registration_number_never_reaches_bank_a`
- `/server/orchestrator/dispatch.py` — `DELEGATION_STARTED` 를 기록하는 부분에서 `minimize.leaves()` 를 쓴다. **이 파일은 읽되 수정하지 마라**

## 결함

`minimize.leaves()` 가 `isinstance(value, dict)` 일 때만 재귀한다. 값이 **리스트**면 그 리스트를 잎 하나로 취급해 경로 하나로 통과시킨다. 결과적으로 **허용된 잎 경로에 리스트를 놓으면 그 안에 무엇이 들어 있든 전부 나간다.**

재현(실행 확인함):

```python
scope = {"agents": ["bank-a"], "fields": {"bank-a": sorted(minimize.AGENT_FIELD_SCOPES["bank-a"])}}
payload = {"damage_detail": [{"resident_registration_number": "910417-1234567"}],
           "victim_name": "홍길동"}
out = minimize.filter_payload(payload, agent_id="bank-a", session_id="s1", consent_scope=scope)
```

```
통과 payload: {"damage_detail": [{"resident_registration_number": "910417-1234567"}], "victim_name": "홍길동"}
주민번호가 은행A로 나갔는가: True
FIELD_BLOCKED 이벤트 수: 0
```

`resident_registration_number` 는 `AGENT_FIELD_SCOPES["credit-guard"]` 에만 있고 `bank-a` 범위에는 없다. 그런데 나갔고, **차단 기록조차 남지 않았다.** `dispatch.py` 가 남기는 "이 에이전트에 나간 필드" 목록도 리스트 내부를 보지 않으므로 실제 전송 내용을 축소해 기록한다 — 감사 로그가 사실보다 적게 말한다.

기존 테스트 `test_unlisted_subfield_of_a_listed_section_is_blocked` 는 하위 필드를 **dict** 로만 넣어 본다. 같은 시나리오를 리스트로 바꾸면 통과한다.

## 작업

`server/orchestrator/minimize.py` 한 파일만 고친다.

### 방침 — 리스트 값은 차단한다

잎 값이 컨테이너(`list`·`tuple`·`set`)면 **범위표에 그 경로가 있더라도 차단**하고 `FIELD_BLOCKED` 에 남긴다.

리스트 내부를 인덱스 경로로 펼쳐 대조하지 **않는다**. 이유: `AGENT_FIELD_SCOPES` 의 잎은 전부 스칼라이고(PROCESS.md 의 법정 서식이 그렇다), 리스트가 정당하게 필요한 필드가 하나도 없다. 기본값이 "통과"가 아니라 "차단"이어야 한다는 이 파일의 원칙을 그대로 적용하면 차단이 맞다. 나중에 리스트가 정말 필요해지면 그때 범위표에 명시적으로 넣고 그 항목만 여는 것이 순서다.

시그니처는 그대로 둔다:

```python
def filter_payload(payload: dict, *, agent_id: str, session_id: str, consent_scope: dict) -> dict: ...
def leaves(payload: dict, prefix: str = "") -> list[tuple[str, object]]: ...
```

`leaves()` 의 동작(리스트를 잎으로 열거)은 바꾸지 않아도 된다. 차단 판정을 `filter_payload` 에서 하든 `leaves` 에서 하든 에이전트 재량이지만, 다음을 반드시 지켜라:

- **차단된 경로는 `FIELD_BLOCKED` 의 `blocked_fields` 에 반드시 나타난다.** 조용히 사라지면 "누가 내 어떤 정보를 받았는지"의 답이 틀리게 된다 (ADR-005).
- **차단한 값은 감사 로그에 적지 않는다.** 경로만 남긴다 — 차단한 값을 로그에 쓰면 차단이 무의미해진다. 이건 기존 코드가 이미 지키는 규율이다.
- `dispatch.py` 가 `minimize.leaves()` 로 "나간 필드" 목록을 만든다. `leaves` 의 반환 형태를 바꾸면 그쪽이 깨진다 — 바꿔야 한다면 `dispatch.py` 를 고치지 말고 `leaves` 의 계약을 유지하는 쪽을 택하라.
- 모듈 독스트링에 리스트를 차단하는 이유를 한두 줄로 남겨라. 이 파일은 이미 "왜 와일드카드를 두지 않는가"를 적어 두고 있다 — 같은 톤으로 이어 쓰면 된다.

### 테스트

**먼저 실패하는 테스트를 쓰고, 실패를 확인한 뒤 구현을 고쳐라** (CLAUDE.md 개발 프로세스: TDD).

`server/tests/test_minimize.py` 에 추가:

- 허용된 잎 경로에 리스트를 놓으면 결과에서 빠지고, 그 경로가 `FIELD_BLOCKED` 의 `blocked_fields` 에 있다.
- 리스트 안에 있던 값이 결과 payload 어디에도 없다.
- 스칼라 값의 기존 통과 동작은 그대로다 (회귀 방지).
- 빈 리스트도 같은 규칙을 따른다 (특례를 만들지 마라).

`server/tests/test_guards_attacks.py` 에 추가:

- `test_injected_resident_registration_number_never_reaches_bank_a` 의 **리스트 판** — 주민등록번호를 허용된 잎 경로 아래 리스트에 숨겨 넣고, 정식 경로(`consent.build_consent_scope` → `minimize.filter_payload`)로만 호출한다. 결과 payload 와 **감사 로그 전체 문자열 덤프** 양쪽에 주민등록번호 값이 없어야 한다. 기존 테스트가 쓰는 카나리아 방식을 그대로 따르라.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q                                                    # 전부 통과
.venv/bin/python -m pytest -q server/tests/test_minimize.py server/tests/test_guards_attacks.py -v
```

추가로, 아래 뮤테이션 확인을 직접 수행하라 — 새 테스트가 진짜로 결함을 잡는지 증명한다:

1. 방금 넣은 리스트 차단 로직을 임시로 되돌린다(원래의 dict 전용 재귀로).
2. `.venv/bin/python -m pytest -q server/tests/test_minimize.py server/tests/test_guards_attacks.py` 를 돌려 **새 테스트가 실패하는지** 확인한다.
3. 구현을 원상 복구하고 다시 통과시킨다. `git status --short` 로 워킹트리에 의도치 않은 변경이 없는지 확인한다.

실패하지 않는다면 그 테스트는 아무것도 증명하지 못하는 것이므로 다시 써라.

## 검증 절차

1. 위 AC 커맨드와 뮤테이션 확인을 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/1-1-hardening/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `AGENT_FIELD_SCOPES` 에 새 경로를 추가하거나 기존 경로를 지우지 마라. 이유: 범위표는 법정 서식과 각 에이전트의 요구 항목에서 온 것이고, 이 step 은 그 표를 바꾸는 게 아니라 표를 우회하는 구멍을 막는 작업이다.
- 와일드카드(`victim.*` 등)를 도입하지 마라. 이유: 서식에 없던 하위 필드의 기본값이 "통과"가 되어 이번 결함과 같은 종류의 구멍이 다시 생긴다.
- `server/orchestrator/dispatch.py`·`consent.py`·`mandate.py` 를 수정하지 마라. 이유: 각각 다른 step 의 소관이고, 한 step 이 여러 모듈을 건드리면 어느 변경이 어느 결함을 고쳤는지 추적할 수 없다.
- `server/agents/**`·`server/mydata/**` 를 수정하지 마라. 이유: 이 결함은 orchestrator 의 필터 문제이지 에이전트 문제가 아니다.
- 기존 테스트를 삭제하거나 약화시키지 마라. 이유: `test_unlisted_subfield_of_a_listed_section_is_blocked` 는 dict 경로를 지키고 있다 — 새 테스트는 그것을 대체하는 게 아니라 리스트 경로를 추가로 막는다.
