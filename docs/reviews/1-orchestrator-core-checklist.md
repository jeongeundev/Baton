# 코드 리뷰 — `feat-1-orchestrator-core` (phase 1)

- **리뷰 대상**: `git diff main..HEAD` 의 `server/` 하위 전부 (구현 12파일 + 테스트 14파일, 약 4,900줄)
- **판단 근거**: `CLAUDE.md`, `docs/ARCHITECTURE.md`, `docs/ADR.md`, 그리고 실제 코드. `phases/` 의 step 지시서와 `index.json` summary 는 읽지 않았다.
- **리뷰 일자**: 2026-08-22 / HEAD `1356659`

## 요약 표

| 항목 | 결과 | 비고 |
|---|---|---|
| 1. 아키텍처 준수 | **OK** | `server/orchestrator/` 12개 모듈이 ARCHITECTURE.md 목록과 정확히 일치. 문서에 없던 `db.py` 는 같은 커밋에서 문서에도 추가됨. ADR-004 경계(orchestrator → `mydata`·`agents` import) 위반 0건 |
| 2. 기술 스택 준수 | **OK** | a2a-sdk·raw sqlite3·표준 hmac·cryptography 만 사용. `server/pyproject.toml` 무변경 = 새 의존성 0. LangGraph·ORM·마이그레이션 도구 없음 |
| 3. 테스트 존재 | **OK** | 신규 12개 모듈 전부 대응 테스트 보유, `pytest -q` → **306 passed**. 다만 TDD 의 *순서* 자체는 커밋 이력으로 증명되지 않음(비고 3-a) |
| 4. CRITICAL 규칙 | **△ 부분 위반** | 4개 중 3개 OK. "에이전트 응답은 데이터로만" 규칙의 경계에서 결함 1건 — 등록된 에이전트의 비정형 응답이 `dispatch_all` **전체를 예외로 중단**시킨다 (재현 확인). 상세: 위반 #1 |
| 5. 빌드 가능 | **OK** | `pytest -q` 306 passed / `npm run lint` 무경고 통과 / `cd web && npm run build` 성공. Python 린터는 프로젝트에 미설정(비고 5-a) |

---

## 항목별 상세

### 1. 아키텍처 준수 — OK

ARCHITECTURE.md 가 선언한 `server/orchestrator/` 구성과 실제 파일이 1:1 로 맞는다. 이번 phase 에서 만들어지지 않은 것은 `main.py`(API·SSE)·`brain.py`(Claude tool runner) 둘뿐이고, 이 둘은 phase 1 범위 밖이다. 문서에 없는 파일을 새로 만든 사례는 없다.

`db.py` 는 원래 문서에 없던 모듈인데, 이를 추가한 커밋(`b56ac26`)이 `docs/ARCHITECTURE.md` 를 함께 갱신했다 — 코드가 문서를 앞지른 상태로 남지 않았다.

**ADR-004(데이터 이원화) 경계 검증**: `server/orchestrator/**` 전체에서 `server.mydata`·`server.agents` 를 import 하거나 그 데이터 파일을 여는 코드는 0건이다. 특히 `profile.py` 는 `server/mydata/server.py` 의 상수를 재사용할 수 있는 자리에서 규격 경로(`/v2/oauth/2.0/token` 등)를 직접 선언하고 HTTP 로만 대화한다 — "실전환은 base_url 교체"가 코드로 증명된다. `minimize.AGENT_FIELD_SCOPES` 가 각 에이전트의 요구 항목을 다시 적는 것도 import 회피를 위한 의도된 중복이며, 파일 상단에 그 이유가 적혀 있다.

> 참고(위반 아님): `server/tests/test_dispatch.py` 는 `server.agents` 와 `server.run` 을 import 한다. CRITICAL 규칙이 금지하는 것은 orchestrator·web 의 코드이고, 이쪽은 실제 A2A 왕복을 mock 없이 검증하기 위한 테스트다 — 오히려 ADR-001 을 증명하는 쓰임이다.

### 2. 기술 스택 준수 — OK

| ADR | 확인 내용 |
|---|---|
| ADR-001 (A2A) | `a2a_client.py` 가 `A2ACardResolver`·`ClientFactory`·`SendMessageRequest` 로만 통신. 자체 REST 경로 없음. `registry.py` 도 카드를 SDK 로만 해석 |
| ADR-003 (Claude SDK, 프레임워크 금지) | 이번 phase 에 LLM 호출 코드 없음(진단은 의도적으로 규칙 기반). LangGraph 등 추가 없음 |
| ADR-005 (SQLite + SSE) | `db.py` 가 raw `sqlite3` 로 스키마를 한 곳에 모음. ORM·Alembic 없음. `audit.list_events(since_id=…)` 커서가 SSE 를 그대로 받도록 설계됨 |
| ADR-006 (HMAC 위임장) | `mandate._sign` 이 표준 `hmac` + `sha256`. JWT 라이브러리 미도입 |
| ADR-009·014 (병렬/웨이브) | `dispatch.dispatch_all` 이 웨이브 내부를 `asyncio.gather` 로 동시 실행, 대기는 웨이브 사이에만 존재 |
| ADR-010 (AES-GCM) | `profile.py` 가 기존 의존성 `cryptography` 의 `AESGCM` 사용 |

`server/pyproject.toml` 은 `main..HEAD` diff 에 아예 등장하지 않는다 — **새 의존성 0개**. 공모전 표절 규정 대응(라이선스 명시) 관점에서 이번 phase 가 새로 만든 부담은 없다.

### 3. 테스트 존재 — OK

신규 구현 12개 모듈 전부에 대응 테스트가 있다.

| 모듈 | 테스트 | 모듈 | 테스트 |
|---|---|---|---|
| `db.py` | `test_db.py` | `registry.py` | `test_registry.py` |
| `audit.py` | `test_audit.py` | `routing.py` | `test_routing.py` |
| `work.py` | `test_work.py` | `consent.py` | `test_consent.py` + `test_guards_attacks.py` |
| `profile.py` | `test_profile.py` | `minimize.py` | `test_minimize.py` + `test_guards_attacks.py` |
| `diagnosis.py` | `test_diagnosis.py` | `mandate.py` | `test_mandate.py` + `test_guards_attacks.py` |
| `a2a_client.py` | `test_a2a_client.py` | `dispatch.py` | `test_dispatch.py` |

테스트 품질이 특히 높은 지점:

- `test_dispatch.py` 는 에이전트를 mock 하지 않고 `create_root_app()` 에 마운트된 **실제 에이전트로 A2A 왕복**을 돌린다. LLM 만 monkeypatch 하므로 `ANTHROPIC_API_KEY` 없이 통과한다.
- 병렬성 증명을 "경과 시간 비교"가 아니라 **최대 동시 진입 수(`probe.max_active >= 3`)** 로 한다 — 느린 CI 에서 흔들리지 않는 올바른 계측이다.
- `test_guards_attacks.py` 의 9개 테스트가 전부 "우회 시도"의 형태다. `test_injected_resident_registration_number_never_reaches_bank_a` 는 결과에서 필드가 빠졌는지뿐 아니라 **감사 로그 전체를 문자열로 덤프해 주민등록번호 값이 어디에도 없는지**까지 확인한다.
- `test_mandate_scope_tampered_in_the_database_fails_the_signature` 는 DB 를 직접 열어 범위를 넓힌 뒤 서명이 막는지 본다 — 서명이 장식이 아님을 증명한다.

**3-a. 비고 (위반 아님)**: `feat(...): step N` 커밋마다 구현과 테스트가 **같은 커밋**에 들어 있어, "테스트를 먼저 쓰고 통과시켰다"는 순서 자체는 git 이력에서 확인할 수 없다. 산출물 요건("테스트가 작성되어 있는가")은 충족한다. 이후 phase 에서 TDD 를 이력으로도 증명하려면 `test:` → `feat:` 두 커밋으로 나누면 된다. 지금 것을 되돌릴 필요는 없다.

### 4. CRITICAL 규칙 — △ 부분 위반

| CRITICAL 규칙 | 결과 | 근거 |
|---|---|---|
| mock 데이터는 소유 디렉토리 내부에만 (ADR-004) | OK | 항목 1 참조. import·파일 읽기 0건 |
| 안전장치는 결정론적 코드 + 테스트 증명 (ADR-006·013) | OK | 아래 상세 |
| 에이전트 응답은 명령이 아닌 데이터로만 | **△** | 고정 키 원칙은 지켜졌으나 파싱 방어가 한 곳에서 뚫린다 → **위반 #1** |
| 전체 브로드캐스트 금지 + 선별 이유 audit 기록 | OK | 아래 상세 |

**결정론적 안전장치 (OK)** — 4계층 모두 LLM 이 아닌 코드다.
- 등록: `registry.register_agent` 가 host 화이트리스트 → path 화이트리스트 → 실제 HTTP 카드 해석 → 프로토콜 버전/바인딩 → **url_mismatch**(카드가 광고한 URL 과 등록 URL 대조) → 중복 순으로 막는다. `seed_registry` 도 같은 함수를 타므로 검증을 건너뛰는 경로가 없다.
- 동의: `require_consent` 에 `skip=` 류 인자가 없다. `no_consent` / `revoked` / `agent_out_of_scope` 를 구분해 화면이 사실을 말할 수 있게 한다.
- 최소화: `filter_payload` 가 **에이전트 요구 범위 ∩ 사용자 동의 범위** 두 겹 교집합. 와일드카드를 두지 않아 새 하위 필드의 기본값이 "차단"이다. 모르는 `agent_id` 는 범위가 비어 전부 차단된다.
- 위임장: `verify_mandate` 가 **서명을 범위·만료보다 먼저** 본다. 서명이 `id·session_id·scope·issued_at·expires_at` 을 함께 덮으므로 DB 직접 수정이 통하지 않는다.

**브로드캐스트 금지 (OK)** — `dispatch_all` 은 인자로 받은 `selections` 만 순회한다. `registry.list_agents()` 를 호출하는 경로가 dispatch 에 없고, `list_agents` 의 docstring 이 "이 목록은 위임 대상이 아니다"라고 못 박는다. 선별 이유는 `ROUTED` 이벤트(선별 + **제외 사유**까지)와 위임 1건마다의 `DELEGATION_STARTED.reason` 에 이중으로 남는다.

---

## 위반 사항과 수정 방안

### 위반 #1 (중) — 에이전트 응답의 비정형 문자열이 위임 전체를 중단시킨다

**위치**: `server/orchestrator/dispatch.py:337-347` (`_create_deadline_work`)

```python
def _create_deadline_work(*, session_id: str, reply: AgentReply) -> Work:
    submission = reply.data.get("written_submission") or {}
    basis = submission.get("basis_date") or (reply.data.get("received_at") or "")[:10]

    return work.create_deadline_work(
        ...,
        basis_date=date.fromisoformat(basis),   # ← 응답 문자열을 검증 없이 파싱
    )
```

`basis` 는 **에이전트가 준 값**이다. 두 키가 모두 없으면 `""`, 형식이 다르면(`2026/08/21`, `2026-08-21T14:02:00+09:00` 등) 어느 쪽이든 `date.fromisoformat` 이 `ValueError` 를 던진다. 이 예외는 `_delegate` 안에서 잡히지 않고, `dispatch_all` 의 `asyncio.gather` 가 `return_exceptions=False` 이므로 **`dispatch_all` 호출 전체가 예외로 중단**된다.

**실제 재현 확인** (`/tmp/repro_deadline.py`, 등록된 은행A 가 `written_submission`·`received_at` 없는 응답을 주도록만 바꿈):

```
dispatch_all 이 예외로 중단됨: ValueError Invalid isoformat string: ''
```

이때의 상태가 나쁘다:
- 은행A 의 위임 Work 는 이미 `FILED` 로 커밋됐고 `DELEGATION_SUCCEEDED` 도 기록됐다.
- 금감원·명의보호도 이미 접수됐다.
- 그런데 호출자는 `DispatchOutcome` 을 받지 못하므로 **접수번호를 하나도 회수하지 못하고**, 웨이브 2(은행B 지급정지)는 **아예 출발하지 않는다**.
- 즉 "골든타임 병렬 실행"이라는 이 제품의 유일한 구조적 차별점이, 등록된 에이전트 한 곳의 응답 형식 하나로 무너진다.

`dispatch.py` 는 다른 모든 자리에서 이 방어를 이미 하고 있다 — `_receipt_number` 는 `isinstance(number, str) and number`, `_failure` 는 `isinstance(code, str)`, `_accepted_receipt` 는 `is not True` 를 확인한다. **`_create_deadline_work` 만 이 규율에서 빠졌다.** 규칙이 없는 게 아니라 한 곳이 빠진 것이므로 수정 범위도 작다.

CRITICAL 규칙 "응답 텍스트가 오케스트레이터의 행동을 지시하게 두지 마라"의 문자 그대로의 위반(프롬프트 주입)은 아니다. 다만 **응답 내용이 허브의 실행 경로를 좌우한다**는 점에서 같은 규칙이 지키려는 것을 어긴다. ADR-007 이 "실서비스 전환은 레지스트리 URL 교체"라고 선언한 이상, 우리가 만들지 않은 은행A 구현이 붙는 상황이 곧 정상 시나리오다.

**수정 방안** (둘 다 적용 권장):

1. **기산일 파싱을 방어한다.** 다른 응답 키와 같은 규율을 적용하고, 파싱 실패 시 시한 Work 를 만들지 않는다. 시한 Work 가 없는 것은 화면에서 복구 가능한 결손이지만, 예외는 전 기관 접수 결과를 통째로 날린다.

```python
def _create_deadline_work(*, session_id: str, reply: AgentReply) -> Work | None:
    """T1 시한 Work. 기산일을 읽을 수 없으면 만들지 않는다 — 응답이 위임을 중단시키지 못한다."""
    submission = reply.data.get("written_submission") or {}
    raw = submission.get("basis_date") or (reply.data.get("received_at") or "")[:10]
    if not isinstance(raw, str):
        return None
    try:
        basis_date = date.fromisoformat(raw)
    except ValueError:
        return None
    return work.create_deadline_work(...)
```

호출부(`dispatch.py:296-299`)는 `None` 을 거른다. 이때 `DEADLINE_SOURCE` 응답에서 기산일을 못 읽었다는 사실은 감사 이벤트로 남겨 화면이 "시한 Work 를 만들지 못했다"를 말할 수 있게 한다 — 조용히 사라지면 사용자는 3영업일 시한을 못 본 채 넘어간다.

2. **웨이브가 한 건의 예외로 통째로 죽지 않게 한다.** `dispatch_all:140` 에 `return_exceptions=True` 를 주고 예외 결과를 `DELEGATION_FAILED` 로 기록한 뒤 나머지 웨이브를 계속 진행한다. `asyncio.gather` 는 `return_exceptions=False` 일 때 첫 예외를 즉시 올리면서 **나머지 코루틴을 await 하지 않은 채 남기므로**, 현재 코드는 orphan task 도 만든다. `a2a_client` 가 `(A2AError, httpx.HTTPError, TimeoutError)` 밖의 예외(SDK 내부 파싱 오류 등)를 그대로 올리는 경로도 같은 안전망에 걸린다 — 그 파일의 docstring 이 약속한 "예외를 올리지 않는다"가 실제로 성립하려면 이 그물이 필요하다.

---

### 지적 #2 (하) — `structured_only` 는 선언·전파되지만 소비처가 없다

**위치**: `server/orchestrator/routing.py:27, 53, 74, 113`

`RoutingRule.structured_only` → `Selection.structured_only` 로 성실히 전달되지만, **`dispatch.py`·`minimize.py`·`a2a_client.py` 어디에서도 읽지 않는다.** grep 결과 소비처는 테스트의 존재 확인 3줄뿐이다.

ADR-008 의 "credit-guard 에는 정형 질의만 보낸다"는 결과적으로 지켜지고 있다 — `minimize.filter_payload` 가 어차피 정형 dict 만 만들기 때문이다. 즉 이 플래그는 지금 아무것도 강제하지 않으면서 "강제되고 있다"는 인상만 준다. 전역 CLAUDE.md §2("요청하지 않은 유연성을 넣지 마라")에 걸리고, 더 나쁘게는 phase 2 에서 `brain.py` 가 자유 텍스트를 붙이려 할 때 이 플래그가 이미 막고 있다고 오인할 여지를 남긴다.

**수정 방안** — 둘 중 하나를 고른다:
- **(권장, 지금)** `structured_only` 를 제거한다. ADR-008 의 보장은 "credit-guard 의 payload 는 `minimize.AGENT_FIELD_SCOPES['credit-guard']` 의 4개 필드로만 구성된다"는 사실 자체이고, 이건 `test_minimize.test_credit_guard_scope_is_exactly_its_required_fields` 가 이미 증명한다.
- **(phase 2 에 자유 텍스트가 실제로 생긴다면)** 그때 소비 지점을 만들고, `structured_only=True` 인 대상에 자유 텍스트가 실리면 차단되는 테스트를 함께 넣는다. 지금 미리 만들 이유는 없다.

---

### 지적 #3 (하) — 루트 README 부재로 오픈소스 라이선스 명시 규칙이 미충족

CLAUDE.md 개발 프로세스: "오픈소스 의존성은 라이선스를 README에 명시 (공모전 표절 규정 대응)". 현재 저장소의 README 는 `server/mydata/README.md` 하나뿐이고 루트 README 가 없다.

**이번 phase 가 만든 문제는 아니다** — `main` 시점에도 없었고, phase 1 은 새 의존성을 하나도 추가하지 않았다. 다만 제출물 요건이므로 마감(9/7 10:00) 전에 닫아야 한다. 현재 명시 대상: `fastapi`, `uvicorn`, `a2a-sdk`, `anthropic`, `httpx`, `cryptography`, `python-dotenv`, `pytest`, `pytest-asyncio` + web 측 의존성.

---

## 항목 5 비고

**5-a. Python 린터 미설정** — `npm run lint` 는 web 전용(ESLint)이고, server 쪽에는 ruff·flake8 등이 `pyproject.toml` 에 없다. 따라서 "빌드 통과"가 Python 코드 스타일을 검증하지는 않는다. 읽은 범위에서 미사용 import·죽은 코드는 없었다(유일한 미사용 심볼이 지적 #2). 도입 여부는 선택 사항이며, 마감이 상수인 상황에서 지금 넣을 필요는 없다고 본다.

**5-b. 실행 결과 원문**
```
.venv/bin/python -m pytest -q   → 306 passed, 100 warnings in 4.14s
npm run lint                    → eslint, 출력 없음(통과)
cd web && npm run build         → ✓ Compiled successfully, 4/4 static pages
```
경고 100건은 전부 `a2a-sdk` 내부의 `DeprecationWarning: label() is deprecated` 로, 우리 코드에서 나온 것이 아니다.

---

## 총평

phase 1 은 문서가 선언한 것을 실제로 지킨다. 특히 세 가지가 눈에 띈다.

1. **ADR-004 경계가 편의를 이겼다.** `profile.py` 가 `server/mydata` 의 상수를 재사용하면 코드는 줄지만 "데이터 이원화" 주장은 무너진다. 규격 경로를 다시 적는 쪽을 택했고, 그 이유가 파일 상단에 남아 있다.
2. **안전장치가 우회 시도로 증명된다.** `test_guards_attacks.py` 는 "동작한다"가 아니라 "뚫으려 해봤는데 막힌다"를 테스트한다. DB 직접 변조까지 시도한다.
3. **병렬성 계측이 올바르다.** 시간 비교가 아니라 동시 진입 수로 재므로 CI 환경에서 거짓 실패하지 않는다.

수정이 필요한 것은 실질적으로 **위반 #1 하나**다. 수정 범위는 함수 하나 + `gather` 인자 하나로 작고, 지금이 고칠 시점이다 — phase 2 의 `main.py`·`brain.py` 가 `dispatch_all` 을 감싸기 시작하면 이 예외의 파급 범위가 API 응답까지 넓어진다. 지적 #2·#3 은 마감 전 아무 때나 처리해도 된다.
