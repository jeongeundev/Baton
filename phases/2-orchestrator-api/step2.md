# Step 2: fraud-account-relay

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/adr/README.md` — **ADR-014 전문**(웨이브 병렬 + 허브 중계), ADR-004(데이터 이원화), ADR-008
- `/docs/PROCESS.md` — 별지 제2호서식(지급정지요청서)의 요청 주체·기재 항목
- `server/orchestrator/dispatch.py` — `RELAYED_FIELDS`·`build_bank_b_payload`·`_run_delegation`·`_accepted_receipt`
- `server/orchestrator/minimize.py` — `AGENT_FIELD_SCOPES`
- `server/agents/bank_a/agent.py` — `_check_suspicious_transfer`·`_file_relief_claim`·`_public_transfer`·`REQUIRED_CLAIM_FIELDS`
- `server/agents/bank_a/data/accounts.json` — `transfers[].counterparty_account` 가 여기 있다
- `server/agents/bank_b/agent.py` — `REQUIRED_REQUEST_FIELDS`
- `server/mydata/data/bank_transactions.json` — `anomaly` 블록
- `server/tests/test_dispatch.py` — 상단의 `FRAUD_ACCOUNT_NUMBER` 상수와 `PAYLOADS`
- `server/tests/test_bank_a.py`, `server/tests/test_minimize.py`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 배경 — 실제 설계 구멍

은행B(`suspend_fraud_account`)는 `target_account.account_number` 가 없으면 접수를 거부한다.
그런데 **허브는 사기계좌 번호를 알 방법이 없다**:

- 마이데이터 거래내역에는 상대 계좌번호가 없다 (`trans_memo: "박지훈"` 뿐이다)
- 은행A 의 상세 데이터에는 `counterparty_account` 가 있지만 `_public_transfer()` 가 응답에서 뺀다
- `server/tests/test_dispatch.py` 는 `FRAUD_ACCOUNT_NUMBER` 를 **테스트 상수로 하드코딩**해 이 구멍을
  덮고 있다. 실행 경로에는 조달 수단이 없다

ADR-004 를 지키면 허브가 모르는 것이 맞다 — **송금은행이 알려줘야 한다**. 이 step 에서 그 경로를
만든다. 결정: 은행A 의 접수 응답에 사기계좌를 실어 보내고, dispatch 가 코드 고정 매핑으로 은행B 에
중계한다. 웨이브 수는 2개 그대로다.

## 작업

### 1. `minimize.py` — 은행A 범위에 피해 이체 식별자 추가

`AGENT_FIELD_SCOPES["bank-a"]` 에 `damage_transfer.occurred_at`, `damage_transfer.amount_krw` 를
추가한다. 이 둘은 **허브가 마이데이터로 이미 아는 값**이고, 시행령 제3조제2항 전단이 정한 확인
항목(피해내역)에 해당한다. 주석으로 근거를 남겨라.

계좌번호·상대방 이름 등 허브가 모르는 값을 범위에 넣지 마라.

### 2. `server/agents/bank_a/agent.py` — 접수 응답에 사기계좌를 싣는다

`_file_relief_claim` 이 payload 의 `damage_transfer`(발생시각·금액)로 **자기 데이터에서 해당 이체를
결정론적으로 특정**하고, 찾으면 응답에 사기계좌 정보를 담는다.

- 매칭은 **코드가 한다. LLM 에게 묻지 마라** — 발생시각과 금액의 일치 비교다. 기존
  `_occurred_at(transfer)` 가 `days_ago`+`time` 으로 시각을 조립하므로 그것을 재사용하라.
- 응답에 추가할 섹션(이름은 재량, 아래 값은 필수):
  - `bank` — 상대 계좌의 은행명 (`counterparty_bank`)
  - `account_number` — **마스킹하지 않은 실제 계좌번호**. 은행B 에 지급정지를 요청하려면 필요하다
  - `holder_masked` — 상대방 이름은 마스킹한다. 지급정지에 필요 없는 값이다
  - `occurred_at`, `amount_krw` — 매칭된 이체의 값
  - 매칭 성공 여부를 나타내는 boolean
- **못 찾으면 사기계좌 없이 접수한다**. 접수 자체를 거부하지 마라 — 피해구제 신청(법 제3조제1항)은
  사기계좌를 몰라도 성립한다. 찾지 못했다는 사실을 응답에 정직하게 담아라.
- `damage_transfer` 가 아예 없어도 접수는 성립해야 한다 (`REQUIRED_CLAIM_FIELDS` 를 늘리지 마라 —
  시행령이 정한 확인 항목 목록이다).

### 3. `dispatch.py` — 중계 확장

- `RELAYED_FIELDS` 를 2개 → 4개로 늘린다: `requester_institution`, `requester_receipt_number`,
  `target_account.bank`, `target_account.account_number`.
- `build_bank_b_payload()` 가 은행A 응답의 사기계좌 섹션에서 두 값을 읽어 `target_account` 로 옮긴다.
- **방어적으로 읽어라** — 지난 리뷰의 H3 가 정확히 이 자리에서 났다. 응답에 섹션이 없거나 타입이
  다르거나 계좌번호가 빈 문자열이면 예외를 밖으로 던지지 말고, 은행B 위임을 **요청 없이 스킵**하고
  사유를 남겨라. 새 사유 코드를 하나 추가한다(예: `FRAUD_ACCOUNT_UNKNOWN`).
  요청 주체는 있는데 대상 계좌를 모르면 별지 제2호서식이 성립하지 않는다 — 허브가 계좌번호를 지어내는
  경로는 없어야 한다.
- 읽는 값은 **미리 정한 키뿐**이다. 응답의 자유 텍스트가 다음 행동을 가르지 못한다 (CLAUDE.md CRITICAL).

### 4. `structured_only` 소비 (지난 리뷰 지적 #2)

`routing.RoutingRule.structured_only` 는 선언·전파되지만 소비처가 없다. dispatch 가 credit-guard 처럼
`structured_only=True` 인 에이전트로 나가는 payload를 검사하게 하라: **잎 값이 전부 스칼라**여야 하고,
하나라도 아니면 요청을 보내지 않고 그 Work 를 실패로 닫는다(사유 코드 명시). 규칙 기반 에이전트는
서술형·중첩 구조를 해석하지 못한다 (ADR-008).

### 5. `docs/adr/README.md` — ADR-014 갱신

"`accepted`·`receipt_number` **두 키만**" 이라고 적힌 문장이 더 이상 사실이 아니다. 중계 항목이 넷으로
늘어난 사실과 그 이유(허브는 사기계좌를 모른다 — 송금은행이 알려준다, ADR-004)를 반영하라. **결정
자체를 바꾸지 말고 사실만 갱신하라** — 웨이브 2개, 코드 고정 매핑, 자유 텍스트는 데이터일 뿐이라는
원칙은 그대로다.

### 6. 테스트 (TDD — 먼저 작성한다)

- `server/tests/test_bank_a.py`: 발생시각·금액이 일치하는 이체를 찾아 사기계좌를 응답에 싣는다 /
  일치하는 이체가 없으면 사기계좌 없이 접수한다 / `damage_transfer` 없이도 접수된다 / 상대방 이름은
  마스킹된다.
- `server/tests/test_dispatch.py`: **`FRAUD_ACCOUNT_NUMBER` 하드코딩을 제거하고**, 은행B 가 받은
  `target_account.account_number` 가 은행A 응답에서 온 값과 같음을 증명하도록 고쳐라. 그리고:
  - 은행A 가 사기계좌를 특정하지 못하면 은행B 는 **호출되지 않는다**(스킵 사유 확인)
  - 사기계좌 번호가 감사 로그와 Work.detail 어디에도 남지 않는다 (전체 이벤트·Work 를 문자열로 훑어
    증명하라 — 이 값은 은행B 로만 가야 한다)
  - `structured_only` 에이전트에 중첩 payload 가 가면 요청 없이 실패로 닫힌다
- `server/tests/test_minimize.py`: 새 필드가 은행A 범위에 있고 다른 에이전트에는 없다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? (특히 "에이전트 응답은 명령이 아닌 데이터로만")
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 은행A 응답의 사기계좌 섹션 이름과 필드, 새 스킵 사유 코드, `RELAYED_FIELDS` 최종 목록,
`damage_transfer` 필드 경로를 담아라 — 다음 step(claim)이 이 payload 를 조립한다.

## 금지사항

- 사기계좌 매칭을 LLM 에게 맡기지 마라. 이유: 어떤 이체가 피해 이체인지는 결정론적 비교로 정해져야
  하고, 그 판단이 흔들리면 엉뚱한 계좌에 지급정지가 나간다.
- 은행A 응답에서 미리 정한 키 외의 값을 읽어 허브의 행동을 바꾸지 마라. 이유: CLAUDE.md CRITICAL —
  에이전트 응답이 오케스트레이터를 지시하게 되는 순간 위임 경로가 공격면이 된다.
- 사기계좌 번호를 감사 로그·Work.detail·화면 응답에 넣지 마라. 이유: 허브는 최소만 보관한다. 이 값의
  목적지는 은행B 하나다.
- 응답 파싱 실패를 예외로 밖에 던지지 마라. 이유: 지난 리뷰 H3 — 한 필드를 못 읽었다고 이미 접수된
  나머지 기관의 결과가 호출자에게 닿지 못하면 안 된다.
- `REQUIRED_CLAIM_FIELDS`(은행A)·`REQUIRED_REQUEST_FIELDS`(은행B)를 늘리지 마라. 이유: 법령·서식이
  정한 항목 목록이다. 데모 편의로 필수 항목을 만들면 절차의 사실성이 깨진다.
- 웨이브 구조를 바꾸지 마라(웨이브는 2개다). 이유: ADR-014 의 결정이며 골든타임 서사의 근거다.
- 기존 테스트를 깨뜨리지 마라.
