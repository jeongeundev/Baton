# 결함 리뷰 — `git diff main..HEAD` (feat-1-orchestrator-core)

리뷰 대상: `server/orchestrator/*.py` (12개 모듈), `server/tests/*.py` (신규 12개 파일).
기준 문서: `CLAUDE.md`, `docs/ARCHITECTURE.md`, `docs/ADR.md`, `docs/PROCESS.md`.
검증 환경: `.venv/bin/python -m pytest -q` → **255 passed** (변경 전 기준). 저장소 파일은 수정하지 않았다
(뮤테이션 테스트는 실행 직후 원본으로 복구했고, `git status --short` 로 clean 을 확인했다).

이 브랜치에는 `main.py`·`brain.py` 가 아직 없다. 따라서 아래 지적 중 "정상 API 로 도달 가능한가"는
**라이브러리 경계까지만** 판단했고, HTTP 경계가 생겼을 때 실재화되는 것은 그렇게 명시했다.

---

## 요약

| # | 심각도 | 위치 | 한 줄 |
|---|---|---|---|
| H1 | 높음 | `minimize.py:106,123-136` | 리스트 값이 잎 열거를 빠져나가 범위 밖 데이터가 통째로 전송되고, 감사 로그는 그 사실을 축소해 기록한다 |
| H2 | 높음 | `mandate.py:124-166` | 위임장의 세션 바인딩이 검증되지 않는다 — 서명이 덮고 있는데 대조하지 않는다 |
| H3 | 높음 | `dispatch.py:340,345` | 에이전트 응답의 `basis_date` 한 필드가 전체 위임을 예외로 중단시킨다 (은행B 미호출) |
| M1 | 중간 | `mandate.py:152,159` | Scope 가 (에이전트 × 행위) 데카르트 곱이다 — 짝이 검증되지 않고 테스트도 없다 |
| M2 | 중간 | `dispatch.py:140` | 웨이브 `gather` 에 예외 격리가 없다 — 형제 코루틴이 취소되지 않고 예외 반환 뒤에도 DB 를 쓴다 |
| M3 | 중간 | `diagnosis.py:68-78` | `diagnose()` 를 두 번 부르면 진단 Work 가 두 개 생긴다. 테스트가 이 사실을 덮는다 |
| M4 | 중간 | `test_dispatch.py:473` | `test_deadline_work_uses_our_spec_not_the_agents_days` 는 주장하는 것을 증명하지 못한다 (뮤테이션 통과) |
| M5 | 중간 | `dispatch.py:352` | `_accepted_receipt` 의 `accepted` 검사를 지워도 255개 테스트가 전부 통과한다 |
| L1~L8 | 낮음 | (아래) | 경합·경계·표시 문제 8건 |
| S1~S4 | 의심 | (아래) | 확신이 부족하거나 현재 코드 경로로는 도달 불가한 4건 |

---

## 높음

### H1. `minimize` 의 잎 열거가 리스트를 뚫는다 — 범위 밖 데이터가 나가고 감사 로그가 이를 축소한다

**위치**: `server/orchestrator/minimize.py:123-136` (`leaves`), `:106` (`filter_payload` 의 대조 루프),
영향은 `server/orchestrator/dispatch.py:236` (`DELEGATION_STARTED` 의 `fields`).

**주장과의 충돌**: CLAUDE.md CRITICAL("범위 밖 필드 차단… 결정론적 코드로 강제"), minimize.py 모듈 독스트링
("범위는 잎 경로를 전부 열거한다… 기본값이 '통과'가 아니라 '차단'이어야 하기 때문이다"),
ADR-005("누가 내 어떤 정보를 받았는지"의 증거력).

**내용**: `leaves()` 는 `isinstance(value, dict)` 일 때만 재귀한다(`:132`). 값이 **리스트**면 그 리스트를
잎으로 취급해 경로 하나로 통과시킨다. 즉 **허용된 잎 경로에 리스트를 놓으면 그 안에 무엇이 들어 있든
전부 나간다.** 게다가 `blocked` 가 비므로 `FIELD_BLOCKED` 감사 이벤트가 **하나도 남지 않고**,
`dispatch.py:236` 이 남기는 "이 에이전트에 나간 필드" 목록도 리스트 내부를 보지 않으므로
실제로 전송된 항목을 축소해서 기록한다.

**재현** (`/tmp/batonprobe/probe1.py`, 실행 확인):

```python
scope = {"agents": ["bank-b"],
         "fields": {"bank-b": sorted(minimize.AGENT_FIELD_SCOPES["bank-b"])}}
payload = {"target_account": {"bank": [{"resident_registration_number": "910417-1234567",
                                        "victim_address": "서울시 …"}]},
           "request_reason": "정상"}
minimize.filter_payload(payload, agent_id="bank-b", session_id="s-1", consent_scope=scope)
```

출력:
```
PASSED PAYLOAD: {"target_account": {"bank": [{"resident_registration_number": "910417-1234567",
                 "victim_address": "서울시 …"}]}, "request_reason": "정상"}
AUDIT fields recorded: ['request_reason', 'target_account.bank']
BLOCKED events: []
```

`bank-a` 도 같다 — `damage_detail` 은 허용 잎이므로
`{"damage_detail": [{"resident_registration_number": "910417-1234567"}]}` 이 그대로 통과한다.
**주민등록번호는 credit-guard 범위에만 있다**는 `test_resident_registration_number_is_only_in_credit_guard_scope`
의 보장이 통신 단계에서 무력화된다.

**도달 경로**: `dispatch.dispatch_all(payloads=...)` 의 payload 조립 주체는 task 2 의 `brain.py`(LLM tool runner)다.
LLM 이 만드는 payload 에 리스트가 섞이는 것은 특이한 경우가 아니라 흔한 경우다.

**참고**: 기존 테스트 `test_unlisted_subfield_of_a_listed_section_is_blocked` 는 하위 필드를 **dict** 로만
넣어 본다. 같은 시나리오를 리스트로 바꾸면 통과한다.

---

### H2. 위임장의 세션 바인딩이 검증되지 않는다

**위치**: `server/orchestrator/mandate.py:124-166` (`verify_mandate` 시그니처에 세션이 없다),
호출부 `server/orchestrator/dispatch.py:202`.

**주장과의 충돌**: mandate.py 독스트링 — "서명이 id·**session_id**·scope·issued_at·expires_at 을 함께
덮으므로 DB 를 직접 열어 범위를 넓히거나 만료를 미루면 검증이 깨진다". 서명은 세션을 덮는데(`:231-243`)
**검증은 세션을 한 번도 대조하지 않는다.**

`dispatch._delegate` 를 보면 동의는 세션 스코프이지만(`consent.require_consent(session_id=session_id, …)`)
위임장은 아니다:

```python
granted = consent.require_consent(session_id=session_id, agent_id=agent_id)
mandate.verify_mandate(mandate_id, agent_id=agent_id, action=skill_id)   # ← 세션 인자 없음
```

**재현** (`/tmp/batonprobe/probe2.py`, 실행 확인):

```
m = issue_mandate(session_id="s-victim", agent_ids=["bank-a"], actions=["file_relief_claim"])
verify_mandate(m.id, agent_id="bank-a", action="file_relief_claim")   → 통과
→ cross-session verify passed: s-victim (호출자 세션은 검사되지 않는다)
```

**영향 두 가지**:
1. 세션 A 에서 발급된 위임장 id 를 가진 호출자가 세션 B 의 dispatch 를 승인시킬 수 있다. id 가 uuid4 라
   추측은 어렵지만, ADR-006 이 주장하는 것은 "추측하기 어렵다"가 아니라 "코드가 강제한다"다.
2. `_deny()`(`:198-205`)가 감사 이벤트를 **`mandate.session_id`** 에 남긴다. 세션 B 에서 거부된 검증이
   세션 A 의 감사 스트림에 나타난다 — 사용자 화면에 그대로 나가는 로그(ADR-005)에 남의 이벤트가 섞인다.

**테스트 공백**: `test_mandate.py`·`test_guards_attacks.py` 어디에도 세션 교차 케이스가 없다.

---

### H3. 에이전트 응답의 `basis_date` 한 필드가 전체 위임을 중단시킨다

**위치**: `server/orchestrator/dispatch.py:337-347` (`_create_deadline_work`), 특히 `:340`·`:345`.

```python
basis = submission.get("basis_date") or (reply.data.get("received_at") or "")[:10]
...
basis_date=date.fromisoformat(basis),      # ← 에이전트가 준 문자열을 검증 없이 파싱
```

**주장과의 충돌**: CLAUDE.md CRITICAL — "에이전트 응답은 명령이 아닌 데이터로만 처리하라. 응답 텍스트가
오케스트레이터의 행동을 지시하게 두지 마라." ADR-014 주의 — "응답의 자유 텍스트는 화면 표시·감사 기록용
데이터일 뿐, 다음 행동을 지시하지 못한다." 지금은 응답의 한 문자열이 **다음 웨이브가 실행되는지 여부**를
결정한다.

**재현** (`/tmp/batonprobe/probe3.py`, 실행 확인) — 은행A 가 `basis_date: "즉시"` 를 돌려주게 하고
정상 경로로 dispatch:

```
DISPATCH RAISED: ValueError Invalid isoformat string: '즉시'
  work: bank-a       delegation filed   BANKA-20260822-0001
  work: fss-relief   delegation filed   None
  bank-b 호출됨? False
```

즉, **은행A 는 접수됐는데 은행B 지급정지 요청은 영영 나가지 않는다.** 시한 Work(T1)도 만들어지지 않고,
호출자는 `DispatchOutcome` 대신 예외를 받는다. 골든타임 시나리오(ADR-009·012)가 통째로 무너진다.
`basis_date` 가 문자열이 아닌 타입이면 `TypeError`, `written_submission` 과 `received_at` 이 모두 없으면
`""` → 같은 `ValueError` 다. `received_at` 이 숫자면 `[:10]` 에서 `TypeError` 다.

같은 성격의 다른 raise 경로: `dispatch.py:218` `registry.get_agent(selection.depends_on).institution` —
라우팅과 디스패치 사이에 에이전트가 사라지면 `AttributeError`.

`a2a_client` 는 "예외를 올리지 않는다"를 설계로 삼고 실제로 지키지만(`a2a_client.py:56,72`),
그 바깥의 `_delegate` 본문은 그 원칙을 따르지 않는다.

---

## 중간

### M1. 위임장 Scope 가 (에이전트 × 행위) 데카르트 곱이다

**위치**: `server/orchestrator/mandate.py:152`, `:159`.

`agents` 와 `actions` 를 **독립적으로** 검사하므로, 발급한 짝이 아닌 조합이 통과한다.

**재현** (`/tmp/batonprobe/probe2.py`):
```
issue_mandate(agents=["bank-a","fss-relief"], actions=["file_relief_claim","draft_relief_application"])
verify_mandate(id, agent_id="fss-relief", action="file_relief_claim")   → 통과
```

PROCESS.md 「PRD와의 차이」 #3 은 **"`fss_relief` 스킬을 '신청 접수'로 만들면 사실 오류"** 라고 명시한다.
현재 위임장은 정확히 그 조합을 승인한다. `_approve()` 가 만드는 실제 위임장(`test_dispatch.py:215-219`)이
바로 이 형태다 — 4개 에이전트 × 4개 스킬 = 16개 조합이 승인된다.

지금은 `routing` 이 에이전트당 스킬을 1개로 고정하므로 실행되지는 않는다. 다만 ADR-006 이 주장하는
"범위(허용 행위) 밖의 실행은 거부된다"는 (에이전트, 행위) 쌍 단위여야 성립한다.

**테스트 공백**: `test_agent_outside_the_mandate_scope_is_blocked` 와
`test_action_outside_the_mandate_scope_is_blocked` 는 각각 범위 **밖**의 값만 시험한다.
둘 다 범위 안이지만 짝이 아닌 조합은 어디에도 없다.

---

### M2. 웨이브 `gather` 에 예외 격리가 없다 — 형제 코루틴이 취소되지 않고 예외 반환 뒤에도 DB 를 쓴다

**위치**: `server/orchestrator/dispatch.py:140-153`.

`asyncio.gather(...)` 를 `return_exceptions=True` 없이 쓴다. 자식 하나가 예외를 던지면 gather 는 즉시
그 예외를 올리지만 **나머지 자식은 취소되지 않는다**(파이썬 표준 동작). 그 자식들은 이후에도
`work.transition`·`audit.record` 를 계속 호출한다.

**재현** (`/tmp/batonprobe/probe5.py`, 실행 확인) — 은행A 가 빠르게 H3 예외를 유발하고
금감원은 1초 뒤 응답하게 한 경우:

```
dispatch_all 예외: ValueError Invalid isoformat string: '즉시'
예외 직후 감사 이벤트 수: 9  | fss-relief work: [('bank-a','filed'), ('fss-relief','in_progress')]
1.5초 뒤   감사 이벤트 수: 11 | works:            [('bank-a','filed'), ('fss-relief','filed')]
예외 반환 후에도 기록이 늘어났는가: True
```

호출자는 이미 예외를 받아 결과를 알 수 없는데, 감사 스트림과 Work 테이블은 계속 변한다.
SSE 로 화면에 실시간 반영되는 구조(ADR-005)에서 "실패했다고 알린 뒤에도 진행 표시가 움직이는" 화면이 된다.

---

### M3. `diagnose()` 를 두 번 부르면 진단 Work 가 두 개 생긴다

**위치**: `server/orchestrator/diagnosis.py:68-78`.

`diagnose()` 는 매 호출마다 무조건 `work.create_work(...)` 한다. 멱등성이 없다.

**재현** (`/tmp/batonprobe/probe4.py`, 실행 확인):
```
진단 Work 개수: 3 | 카드 동일: True
제목들: ['⚠ 이상거래 의심: 오늘 14:02 498만원 이체 — 평소 패턴과 다름'] × 3
DIAGNOSED 감사 이벤트 수: 3
```

**테스트가 이 사실을 덮는다**: `test_diagnosing_twice_gives_the_same_card` 는 정확히 이 상황
(diagnose 2회)을 만들면서 카드의 동일성만 단언하고 Work 개수는 보지 않는다. 반대로
`test_a_diagnosed_work_is_created` 는 1회 호출에서만 `list_works == [result.work.id]` 를 확인한다.
두 테스트를 합쳐도 "두 번 눌러도 보드가 같다"는 보장은 나오지 않는다 — 오히려 그 반대가 사실이다.
심사자가 진단 버튼을 두 번 누르면 보드에 같은 카드가 두 장 쌓인다.

---

### M4. `test_deadline_work_uses_our_spec_not_the_agents_days` 가 주장하는 것을 증명하지 못한다

**위치**: `server/tests/test_dispatch.py:473-486`.

테스트 이름과 독스트링의 주장은 "일수는 DEADLINE_SPECS 에서 온다 — 응답이 시한을 바꾸면 응답이 행동을
지시하는 것이다". 하지만 mock 은행A 가 돌려주는 `written_submission.days` 는 **3** 이고
`DEADLINE_SPECS["T1"].days` 도 **3** 이다. 두 값이 같으므로 어느 쪽에서 읽든 단언이 통과한다.

**뮤테이션 확인** — `_create_deadline_work` 이 응답의 `days` 를 detail 에 그대로 쓰도록 고친 뒤:

```
$ pytest server/tests/test_dispatch.py -q
16 passed
```

`assert deadline.due_at == work.add_business_days(basis, 3)` 도 구현을 그대로 다시 호출하는 형태라
`add_business_days` 가 깨져도 통과한다(그 계산 자체는 `test_work.py:245-262` 가 실제 날짜로 고정해
검증하므로 별도 문제는 아니다).

이 주장을 증명하려면 에이전트가 `days: 30` 같은 다른 값을 돌려주게 하고 결과가 여전히 3인지 봐야 한다.

---

### M5. `_accepted_receipt` 의 `accepted` 검사는 어떤 테스트도 건드리지 않는다

**위치**: `server/orchestrator/dispatch.py:350-354`.

```python
def _accepted_receipt(reply):
    """중계의 전제 — 은행A 가 실제로 접수했고 접수번호가 있는가. 읽는 키는 이 둘뿐이다."""
    if reply.status != a2a_client.OK or reply.data.get("accepted") is not True:
        return None
    return _receipt_number(reply)
```

**뮤테이션 확인** — `reply.data.get("accepted") is not True` 조건을 제거한 뒤 전체 스위트:

```
$ pytest server/tests -q
255 passed
```

이유: mock 은행A 는 거절할 때 `accepted: False` **와 함께** `receipt_number` 도 빼기 때문에
`_receipt_number` 쪽 검사만으로 항상 걸린다. `{"accepted": False, "receipt_number": "BANKA-…"}` 처럼
두 값이 어긋나는 응답(고장난 에이전트·사칭 에이전트)이 정확히 이 검사가 존재하는 이유인데,
그 경우가 테스트에 없다.

(대조군: 같은 함수의 다른 절반 — `_delegate` 의 `agent_id in RECEIPT_KEYS and receipt_number is None` —
을 제거하면 2개 테스트가 실패한다. 즉 스위트는 한쪽만 지키고 있다.)

---

## 낮음

### L1. `work.transition` 의 read-modify-write 경합 — 종착 상태 보장이 깨진다
`server/orchestrator/work.py:142-158`. 가드 검사(`get_work`)와 `UPDATE` 가 서로 다른 커넥션·트랜잭션이다.
스레드 2개가 동시에 같은 Work 를 전이시키면 둘 다 가드를 통과한다.

재현(`/tmp/batonprobe/probe7.py`, 3회 모두 동일):
```
예외: []
최종 상태: filed
WORK_UPDATED 이벤트: [{'from':'in_progress','to':'failed'}, {'from':'in_progress','to':'filed'}]
```
감사 로그에 둘 중 하나는 거짓인 전이가 남는다. 현재 `dispatch` 는 Work 하나를 코루틴 하나만 만지고
DB 호출 사이에 `await` 이 없어 실재하지 않는다. 다만 `main.py` 가 `def` 엔드포인트(Starlette 스레드풀)로
`/ack` 를 노출하는 순간 dispatch 와 겹칠 수 있다.

### L2. `get_active_consent` 의 tie-break 가 UUID 순이다
`server/orchestrator/consent.py:127,159`. `ORDER BY granted_at, id` 인데 `granted_at` 은 초 단위
(`db.py:21` `timespec="seconds"`)이고 `id` 는 uuid4 문자열이다. 같은 초에 활성 동의가 둘이 되면
`active[-1]` 은 "가장 최근"이 아니라 "UUID 사전순 최대"를 고른다 — 어느 범위가 이기는지가 비결정적이다.
`works` 가 `ORDER BY created_at, rowid`(`work.py:191`)로 삽입 순서를 쓰는 것과 대비된다.
`grant_consent` 가 이전 것을 먼저 철회하므로 단일 스레드에서는 도달 불가. 동시 grant 로만 실재한다.

### L3. `profile._list_transactions` 에 커서 진행 검사·페이지 상한이 없다
`server/orchestrator/profile.py:155-172`. 정보제공자가 같은 `next_page` 를 반복해 돌려주면 무한 루프이고
`transactions` 가 무한히 커진다. 현재 mock(`mydata/server.py:_page`)은 인덱스 기반이라 종료하지만,
ADR-010 의 주장은 "실전환 시 엔드포인트만 교체"이므로 상대는 우리 코드가 아니게 된다.

### L4. 레지스트리 중복 검사와 INSERT 사이의 경합
`server/orchestrator/registry.py:145-159`. `get_agent(agent_id) is not None` 확인 후 별도 커넥션으로
INSERT 한다. 동시 등록이면 `sqlite3.IntegrityError` 가 그대로 올라간다(사유 코드가 아니라 500).
기업 콘솔의 등록 버튼 더블클릭으로도 재현 가능한 형태다.

### L5. `routing.select_agents` 의 알 수 없는 situation 은 `KeyError`
`server/orchestrator/routing.py:90` `PLAYBOOKS[situation]`. `situation` 이 클라이언트에서 오면
사유 있는 거부가 아니라 미처리 예외다. registry 가 "검증 실패는 예외가 아니라 사유 코드"라는 원칙을
지키는 것과 대비된다.

### L6. 금감원 Work 가 "접수됨(filed)"으로 끝난다
`server/orchestrator/dispatch.py:278-282` + `work.py:33`(`FILED → "접수됨"`).
`fss-relief` 는 `RECEIPT_KEYS` 에 없으므로 접수번호 없이 `FILED` 가 되고, 보드에는
**"금융감독원 피해구제 — 피해구제 신청 초안 작성 / 접수됨"** 으로 표시된다.
PROCESS.md #3·「PRD와의 차이」 #3 은 "금감원은 피해구제 신청서를 직접 접수하지 않는다"를 명시적 경계로
잡아 두었다. `test_receipt_numbers_are_collected_and_their_works_are_filed:455` 가 이 상태를 고정하고 있다.
상태 enum 에 "완료/회신됨"이 없어 생긴 문제로 보인다.

### L7. `create_deadline_work` 의 `detail_extra` 가 spec 값을 덮어쓸 수 있다
`server/orchestrator/work.py:266-276`. `**(detail_extra or {})` 가 맨 뒤라 `days`·`legal_basis` 등
법정 값이 호출자 값으로 대체된다. 현재 호출부는 `{"source_agent_id": …}` 뿐이라 실재하지 않지만,
"응답이 시한을 바꾸지 못한다"(M4)를 코드로 지키려는 지점에 열린 문이 하나 있는 셈이다.
`test_detail_extra_is_merged_into_deadline_detail` 은 병합만 확인하고 우선순위는 보지 않는다.

### L8. 통과 payload 가 입력의 리스트·객체를 공유한다(별칭)
`server/orchestrator/minimize.py:108`(`_put(passed, path, value)`). 잎 값이 리스트면 결과 dict 는 입력과
같은 객체를 가리킨다. `test_filter_does_not_mutate_the_input:130-141` 은 `before = {**payload}` 의
**얕은** 복사와 비교하므로 중첩 변형을 잡지 못한다. 현재 아무도 변형하지 않아 무해하지만,
H1 과 같은 뿌리(리스트를 값으로 취급)에서 나온다.

---

## 의심 (확신 부족 / 현재 코드 경로로는 도달 불가)

### S1. `consent`·`mandate` scope 의 타입 혼동
`consent.py:151` 의 `agent_id not in consent.scope.get("agents", [])` 는 `agents` 가 **문자열**이면
부분 문자열 검사가 된다. 재현(`probe2.py`):
```
grant_consent(session_id="s-x", scope={"agents": "bank-a", "fields": {}})
require_consent(session_id="s-x", agent_id="a")   → 통과
```
`build_consent_scope` 는 항상 리스트를 만들므로 현재 도달 불가다. `mandate.issue_mandate` 는
`list(agent_ids)` 로 정규화해 같은 실수를 막는다(문자열을 주면 글자 리스트가 되어 fail-closed).
`grant_consent` 에는 그 정규화가 없다 — `main.py` 가 클라이언트 scope 를 그대로 넘기면 실재한다.
`minimize` 쪽은 `frozenset(...)` 교집합이라 fail-closed 다(확인함).

### S2. `registry._normalize` 가 scheme 을 검증하지 않는다
`registry.py:210-221`. `//baton.test/agents/credit-guard` 를 넣으면 host·path 검사를 **통과**하고
`base_url` 이 `"://baton.test/agents/credit-guard"` 라는 깨진 문자열이 된다(그 뒤 `url_mismatch` 로 걸린다).
adversarial URL 14종을 돌려 본 결과(`probe6.py`) 전부 fail-closed 였고 우회는 찾지 못했다.
다만 "거부 사유가 실제 원인과 다르다"는 점과 scheme 미검증은 남는다.

### S3. `supported_interfaces[0]` 만 본다
`registry.py:125`. 카드가 인터페이스를 여러 개 광고하고 JSONRPC 가 첫 번째가 아니면
`protocol_unsupported` 로 **잘못 거부**된다. 보안 방향으로는 안전(fail-closed)하지만
ADR-013 의 "표준만 지키면 붙는다"는 서사와 어긋날 수 있다. 실제 카드 형태를 확인하지 못해 의심으로 둔다.

### S4. "두 겹 교집합"이 현재 경로에서는 항상 항등이다
`minimize.py:7-11` 은 통과 조건이 ①에이전트 범위 ∩ ②사용자 동의 범위라고 설명하지만,
`consent.build_consent_scope`(`consent.py:47-55`)가 ②를 ①에서 그대로 만든다. 결과적으로 실행 경로에서
②는 항상 ①과 같고, "①만 보면 사용자의 승인이 장식이 된다"는 우려가 그대로 현실이 된다.
ADR-006 이 항목 단위 동의를 MVP 제외로 명시했으므로 의도된 트레이드오프일 수 있어 의심으로 둔다.
(`test_field_the_user_did_not_consent_to_is_blocked…` 는 좁은 scope 를 손으로 만들어 교집합 로직 자체는
증명한다. 다만 그 좁은 scope 를 만드는 코드는 아직 없다.)

---

## 문제 없다고 판단한 것

확인해 봤고 실제로 방어되고 있는 항목들이다. 억지로 지적을 만들지 않기 위해 남긴다.

- **레지스트리 URL 검증**: host·path 화이트리스트 + `url_mismatch` 는 14종의 adversarial URL
  (대문자 host, `:80`, userinfo, `..`, 쿼리·프래그먼트, https, 공백)에 대해 전부 fail-closed 였다.
  `seed_registry` 도 같은 경로를 타고, `test_seed_goes_through_the_same_validation` 이 이를 증명한다.
- **HMAC 서명 범위**: DB 를 직접 열어 scope 를 넓히는 공격은 `test_mandate_scope_tampered_in_the_database_fails_the_signature`
  가 실제로 시도하고 막는다. 검증 순서(서명 → 철회 → 만료 → 범위)도 옳다.
- **`a2a_client` 의 예외 봉쇄**: `AgentCardResolutionError` 가 `A2AError` 하위임을 확인했고
  (`AgentCardResolutionError → A2AClientError → A2AError`), 타임아웃·도달 실패·규격 밖 봉투가 전부
  정규화된 `AgentReply` 로 돌아온다. `MALFORMED_ENVELOPE` 는 실제 규격위반 에이전트를 마운트해 검증한다.
- **웨이브 병렬성**: `probe.max_active >= 3` 은 순차 구현이면 1이 되므로 실제로 병렬성을 증명한다
  (경과 시간 비교를 피한 것도 옳은 판단이다).
- **`add_business_days`**: 초일 불산입 + 주말 제외가 금·수·토 기산 각각에 대해 실제 날짜로 고정 검증된다.
  공휴일 미반영은 `holidays_considered: False` 로 데이터에 드러난다.
- **`_receipt_number` 의 타입 검사**: `isinstance(number, str) and number` — 숫자·빈 문자열 접수번호는
  fail-closed 다.
- **`_failure`**: 에이전트의 `code`·`message` 타입을 검사하고, 업무 데이터(`rejected_reason` 등)를
  허브 판단에 쓰지 않는다.
- **`build_waves`**: 순환 의존(자기 참조 포함)에서 `ValueError`, 의존 대상 미선별 시 연쇄 skip 이
  선별 순서와 무관하게 수렴한다(양쪽 순서로 확인).
- **`diagnosis` 의 결정론**: 기준일을 `date.today()` 가 아니라 프로필의 `fetched_at` 에서 가져오고,
  `_flag` 의 `max` 는 안정적이며, 출금 1건뿐이면 지목하지 않는다. 거래 상대 원문이 카드·Work·감사 어디에도
  남지 않는 것을 카나리아 테스트가 실제로 확인한다.
- **`profile` 의 AAD 바인딩**: `session_id.encode()` 를 AAD 로 써서 다른 세션 레코드로 옮겨 붙이면
  복호화가 실패한다. 마스킹 경계값(길이 7/8)도 올바르다.
- **`connect()` 의 롤백**: 예외 시 롤백이 `test_exception_inside_connect_rolls_back` 로 증명된다.

---

## 부록: 재현 스크립트

전부 `/tmp/batonprobe/` 에 있다(저장소 밖). 각각 임시 DB(`BATON_DB_PATH`)를 쓰므로 부작용이 없다.

| 파일 | 검증 대상 |
|---|---|
| `probe1.py` | H1 — minimize 리스트 우회 |
| `probe2.py` | H2·M1·S1 — 위임장 세션·데카르트 곱, consent 타입 혼동 |
| `probe3.py` | H3 — `basis_date` 로 인한 dispatch 중단 |
| `probe4.py` | M3 — 진단 Work 중복 |
| `probe5.py` | M2 — gather 예외 후 고아 코루틴의 DB 쓰기 |
| `probe6.py` | S2 — 레지스트리 URL 정규화 (14종) |
| `probe7.py` | L1 — Work 전이 경합 |

뮤테이션 테스트(M4·M5)는 `server/orchestrator/dispatch.py` 를 임시 수정 후
`cp /tmp/batonprobe/*.bak` 로 복구했다. 리뷰 종료 시점 `git status --short` = clean.
