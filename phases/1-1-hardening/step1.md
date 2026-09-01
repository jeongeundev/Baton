# Step 1: mandate-binding

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — CRITICAL 규칙, 특히 「위임장 없는 실행 차단(mandate)은 결정론적 코드로 강제하고 테스트로 증명하라」
- `/docs/adr/README.md` — **ADR-006(동의 게이트와 위임장은 결정론적 코드로 강제 — Scope·Audit·Reversal)**, ADR-005(감사 로그)
- `/docs/PROCESS.md` — 「PRD와의 차이」 절. 특히 **금감원은 피해구제 신청서를 직접 접수하지 않는다**는 경계
- `/server/orchestrator/mandate.py` — 주 수정 대상
- `/server/orchestrator/dispatch.py` — `_delegate` 안의 `verify_mandate` 호출부. **이 호출 한 줄만 고친다**
- `/server/orchestrator/consent.py` — 세션 스코프를 지키는 게이트의 본보기 (`require_consent(session_id=..., agent_id=...)`)
- `/server/tests/test_mandate.py`, `/server/tests/test_guards_attacks.py`, `/server/tests/test_dispatch.py` — 호출부가 전부 바뀐다

## 결함 두 가지

### 결함 A — 위임장의 세션 바인딩이 검증되지 않는다

`mandate.py` 독스트링은 "서명이 id·**session_id**·scope·issued_at·expires_at 을 함께 덮는다"고 적고 실제로 서명은 세션을 덮는다. 그런데 **검증이 세션을 한 번도 대조하지 않는다.**

```
verify_mandate 시그니처: (mandate_id: str, *, agent_id: str, action: str) -> Mandate
```

재현(실행 확인함): 세션 `s-피해자A` 로 발급한 위임장 id 로 `verify_mandate` 를 부르면, 호출자가 어느 세션이든 통과한다.

같은 파일의 `_deny()` 는 감사 이벤트를 **`mandate.session_id`** 에 남긴다. 세션 B 에서 거부된 검증이 세션 A 의 감사 스트림에 나타난다 — SSE 로 사용자 화면에 그대로 나가는 로그(ADR-005)에 남의 이벤트가 섞인다.

대조: `dispatch._delegate` 에서 동의는 세션 스코프인데 위임장만 아니다.

```python
granted = consent.require_consent(session_id=session_id, agent_id=agent_id)
mandate.verify_mandate(mandate_id, agent_id=agent_id, action=skill_id)   # ← 세션 인자 없음
```

### 결함 B — Scope 가 (에이전트 × 행위) 데카르트 곱이다

`scope` 가 `{"agents": [...], "actions": [...]}` 이고 `verify_mandate` 가 둘을 **독립적으로** 검사한다. 발급한 적 없는 조합이 통과한다.

재현(실행 확인함):

```python
issue_mandate(session_id="s2", agent_ids=["bank-a", "fss-relief"],
              actions=["file_relief_claim", "draft_relief_application"])
verify_mandate(id, agent_id="fss-relief", action="file_relief_claim")   # → 통과
```

`fss-relief` 에게 `file_relief_claim`(피해구제 신청 접수) 실행이 승인된다. PROCESS.md 「PRD와의 차이」는 금감원이 신청서를 직접 접수하지 않는다는 것을 명시적 경계로 잡아 두었는데, 위임장이 정확히 그 조합을 허가한다. `test_dispatch.py` 의 `_approve()` 가 만드는 실제 위임장이 이 형태다 — 4 에이전트 × 4 스킬 = 16개 조합.

지금은 `routing` 이 에이전트당 스킬을 1개로 고정하므로 실행되지 않는다. 다만 ADR-006 이 주장하는 "범위 밖의 실행은 거부된다"는 (에이전트, 행위) **쌍** 단위여야 성립한다.

## 작업

### 1) `mandate.py` — scope 를 grants 로 바꾸고 세션을 검증한다

```python
def issue_mandate(*, session_id: str, grants: dict[str, list[str]],
                  ttl_minutes: int = DEFAULT_TTL_MINUTES) -> Mandate: ...

def verify_mandate(mandate_id: str, *, session_id: str, agent_id: str, action: str) -> Mandate: ...
```

- `grants` 는 `{에이전트 id: [허용 skill_id, ...]}` 다. 저장되는 `scope` 는 `{"grants": {...}}` 형태로 두어라. 서명이 scope 전체를 덮으므로 구조 변경이 서명에 자동으로 반영된다.
- `verify_mandate` 는 `action` 이 `grants[agent_id]` 안에 있는지 본다. 에이전트와 행위를 따로 검사하는 경로를 남기지 마라.
- **세션 대조를 추가한다.** 거부 코드는 `session_mismatch` 로 새로 만든다. 기존 코드(`not_found`·`bad_signature`·`expired`·`revoked`·`agent_out_of_scope`·`action_out_of_scope`)는 유지한다.
- **검사 순서**: 서명 → 세션 → 철회 → 만료 → 범위. 서명을 가장 먼저 보는 현재 순서는 옳다(저장된 값이 발급된 그대로인지 확인하기 전에는 무엇도 신뢰할 수 없다). 세션은 그 다음이다.
- **감사 이벤트는 호출자의 세션에 남긴다.** 지금은 `_deny` 가 `mandate.session_id` 를 쓴다 — 이걸 호출자가 준 `session_id` 로 바꿔라. 위임장을 찾을 수 없을 때도 호출자 세션에 남긴다(`UNKNOWN_SESSION_ID` 상수는 더 이상 필요 없다면 지워라).
- `MANDATE_ISSUED`·`MANDATE_REVOKED` 감사 detail 도 새 구조에 맞춰 `grants` 를 담아라. 위임장 카드가 이 값을 그대로 화면에 쓴다 — 화면에 보인 것과 실제로 허가된 것이 같은 데이터에서 나와야 한다.
- 독스트링의 Scope 설명을 새 구조에 맞게 고쳐라. 지금 문서와 코드가 어긋난 상태(세션을 덮는다면서 안 본다)가 이 결함의 시작이었다.

### 2) `dispatch.py` — 호출 한 줄

`_delegate` 의 `verify_mandate` 호출에 `session_id=session_id` 를 넘긴다. **이 파일에서 다른 것은 건드리지 마라** — 나머지는 step 2 소관이다.

### 3) 호출부 갱신

`issue_mandate(agent_ids=..., actions=...)` 를 쓰는 곳이 테스트에만 있다:

- `server/tests/test_dispatch.py:215` (`_approve`) — `{selection.agent_id: [selection.skill_id] for selection in selections}` 로 바꾼다. 이렇게 하면 실제 위임장이 라우팅이 고른 짝만 허가하게 된다.
- `server/tests/test_dispatch.py:411`, `:424`
- `server/tests/test_guards_attacks.py:51` 및 그 아래 `verify_mandate` 호출 전부
- `server/tests/test_mandate.py`

### 4) 테스트

**먼저 실패하는 테스트를 쓰고, 실패를 확인한 뒤 구현을 고쳐라.**

`server/tests/test_guards_attacks.py` 에 추가(이 파일의 성격에 맞게 "우회 시도" 형태로):

- **세션 교차**: 세션 A 로 발급한 위임장 id 로 세션 B 의 실행을 승인시키려 하면 `session_mismatch` 로 막힌다.
- **감사 격리**: 그 거부 이벤트가 **호출자 세션에 남고, 발급 세션의 스트림에는 나타나지 않는다**. `audit.list_events(session_id=...)` 로 양쪽을 확인하라.
- **짝이 아닌 조합**: `{"bank-a": ["file_relief_claim"], "fss-relief": ["draft_relief_application"]}` 로 발급한 뒤 `agent_id="fss-relief", action="file_relief_claim"` 을 시도하면 막힌다. 두 값 모두 위임장 안에 존재하지만 짝이 아니다 — 기존 테스트들은 범위 **밖**의 값만 시험하므로 이 케이스를 잡지 못한다.

`server/tests/test_mandate.py` 는 새 시그니처에 맞게 갱신하고, DB 를 직접 열어 `grants` 를 넓히면 서명이 막는다는 기존 테스트가 새 구조에서도 성립하는지 확인하라.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q                                                    # 전부 통과
.venv/bin/python -m pytest -q server/tests/test_mandate.py server/tests/test_guards_attacks.py -v
```

추가로 뮤테이션 확인을 직접 수행하라:

1. `verify_mandate` 의 세션 대조를 임시로 제거한다 → 새 세션 교차 테스트가 **실패해야** 한다.
2. 짝 검사를 다시 (에이전트 독립 + 행위 독립) 검사로 임시로 되돌린다 → 새 짝 테스트가 **실패해야** 한다.
3. 둘 다 원상 복구하고 통과시킨다. `git status --short` 로 워킹트리를 확인한다.

## 검증 절차

1. 위 AC 커맨드와 뮤테이션 확인을 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가? (서명은 계속 표준 라이브러리 `hmac` — JWT 라이브러리를 도입하지 마라)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/1-1-hardening/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `verify_mandate` 에 검증을 건너뛰는 인자(`skip=`·`trusted=` 등)를 만들지 마라. 이유: 우회 경로가 하나라도 있으면 ADR-006 의 주장 전체가 무력화된다. 이 파일이 이미 그렇게 적어 두었다.
- 기존 위임장과의 호환을 위한 마이그레이션 코드를 쓰지 마라. 이유: 위임장은 TTL 30분의 데모 세션 데이터이고, DB 는 재기동마다 새로 만들어도 되는 것이다. 호환 코드는 순수 비용이며 두 구조를 동시에 받는 순간 검증 경로가 둘로 갈라진다.
- 금액 한도 같은 조건 필드를 새로 넣지 마라. 이유: 이 시나리오의 위임 행위는 "각 기관 신청서 제출까지"이고 금전 이동이 없다 (ADR-006 트레이드오프).
- `dispatch.py` 에서 `verify_mandate` 호출 한 줄 외에 아무것도 고치지 마라. 이유: `gather` 예외 격리와 응답 파싱 방어는 step 2 의 작업이고, 두 변경이 한 커밋에 섞이면 어느 쪽이 무엇을 고쳤는지 알 수 없다.
- `consent.py`·`minimize.py` 를 수정하지 마라. 이유: 다른 step 의 소관이다.
- 기존 테스트를 깨뜨리지 마라. 호출부 시그니처 변경으로 인한 갱신은 예외이며, 그 경우에도 **테스트가 검증하던 내용은 그대로 유지**하라.
