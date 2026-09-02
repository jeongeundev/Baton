# Step 2: transfer-capabilities

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/AGENT_NETWORK_DESIGN.md` §1 "Capability 어휘", §4 "검증 기준 — 두 번째 workflow"
- `/docs/adr/004-split-data-ownership.md` — 상세는 기관 안에 남긴다
- `/docs/adr/013-agent-registration-validation.md`
- `server/orchestrator/capabilities.py` — 이 step 이 어휘를 추가할 곳
- `server/orchestrator/minimize.py` — 특히 `leaves` 와 `filter_payload` 의 `CONTAINER_TYPES`
- `server/agents/bank_a/agent.py` — 스킬·정책·mock 데이터·접수번호 발급 패턴이 전부 여기 있다
- `server/agents/bank_b/agent.py`
- `server/agents/common/policy.py` 의 `policy_extension`
- `server/agents/common/card.py`, `server/agents/common/executor.py`
- `server/tests/test_bank_a.py`, `server/tests/test_bank_b.py`, `server/tests/test_agent_policy.py`

## 배경

이 task 는 두 번째 workflow(계좌이동)를 넣어 **`server/orchestrator/` 의 diff 가 0**임을 증명한다.
ADR-015 는 `capabilities.py` 의 어휘 추가만 예외로 허용한다 — 마이데이터가 표준 API 규격에 새 API 를
추가하는 것과 같기 때문이다.

이 step 은 **기관 쪽**만 만든다. workflow 파일은 다음 step 이 만든다. 순서를 이렇게 둔 이유는,
기관이 먼저 능력을 광고하고 있어야 workflow 가 그것을 **발견**하는 것이 되기 때문이다. 반대 순서면
workflow 에 맞춰 기관을 만든 것이 된다.

**계좌이동 제도** — 자동이체 출금계좌를 다른 은행 계좌로 옮기는 실제 제도다. 신규 은행에 신청하면
기존 은행의 자동이체 출금이 해지되고 신규 계좌로 등록된다. 우리 구조에서는 은행A 가 **빼는 쪽**,
은행B 가 **받는 쪽**이다. 사기 workflow 에서 은행A 가 피해구제 접수, 은행B 가 지급정지였던 것과
**같은 두 기관이 다른 능력으로** 참여한다 — 이것이 이 task 가 보이려는 것이다.

## 작업

### 0. 먼저 기준점 태그를 찍는다

이 step 의 **가장 먼저** 실행할 명령이다. 다음 step 들의 diff 0 검증 기준점이 된다.

```bash
git tag -f baton/before-transfer HEAD
```

### 1. `server/orchestrator/capabilities.py` — capability 2종 추가

기존 4종과 같은 모양으로 추가한다. **기존 4종은 건드리지 마라.**

```
transfer_out_autopay   "자동이체 출금계좌 해지"   receipt_key="receipt_number"  result_type="filing"
transfer_in_autopay    "자동이체 출금계좌 등록"   receipt_key="receipt_number"  result_type="registration"
```

- `result_type` 은 반드시 기존 값 중에서 골라라(`filing`·`draft_received`·`registration`).
  이유: web 의 `lib/corp-requests.ts` 가 이 값으로 접수 확인 버튼과 남은 건수를 판단한다.
  새 값을 만들면 기업 콘솔이 조용히 죽는다.
- `fields_vocab` 은 아래 §2·§3 의 정책 `requires` 를 모두 포함해야 한다.

**필드 어휘를 정할 때 반드시 지킬 제약:** `minimize.filter_payload` 는 값이 `list`·`tuple`·`set` 이면
그 필드를 **차단한다**(`CONTAINER_TYPES`). 그래서 자동이체 **목록 자체는 기관 간에 전달할 수 없다.**
건수·합계 같은 스칼라 요약만 어휘에 넣어라. 목록 상세는 각 은행 안에 남는다(ADR-004).

### 2. 은행A — `transfer_out_autopay` 스킬·정책·데이터

`server/agents/bank_a/agent.py` 에 추가한다. 기존 스킬 2개와 `file_relief_claim` 정책은 그대로 둔다.

- `SKILLS` 에 `AgentSkill(id="transfer_out_autopay", ...)` 추가.
- `POLICY` 의 `skills` 에 항목 추가. `requires` 는 신청인 확인과 대상 계좌 특정에 필요한 최소로.
  `purpose` 는 다른 스킬처럼 무엇을 위해 받는지 한 문장으로.
- `POLICY` 의 `shares` 에 항목 추가. 접수번호는 지금처럼 `to: ["*"]`, 자동이체 요약 스칼라는
  **`to: ["transfer_in_autopay"]`** 로 좁혀라. 이유: 받는 쪽 은행에만 필요한 정보이며, 범위를
  좁히는 것 자체가 이 프로젝트가 보이려는 통제다.
- `handle()` 의 분기에 새 skill_id 를 더한다. 응답에는 최소한 아래가 있어야 한다:
  접수 여부, 접수번호, 해지 대상 자동이체 **건수**와 **월 합계 금액**, 해지 예정 시점.
  개별 자동이체의 상세(수취인·계좌번호)는 **응답에 넣지 마라** — 은행 안에 남는다.
- mock 데이터는 `server/agents/bank_a/data/` 안에 둔다. 기존 `accounts.json` 에 자동이체 목록을
  더하거나 새 파일을 만들어도 된다. 자동이체는 최소 3건 이상 두어라(월세·통신요금·카드대금 등).
- 접수번호는 기존 `_issue_receipt_number()` 패턴을 그대로 쓴다. **LLM 이 만들면 안 된다** —
  감사·환류의 대조 키다.

### 3. 은행B — `transfer_in_autopay` 스킬·정책·데이터

`server/agents/bank_b/agent.py` 에 추가한다. 기존 `suspend_fraud_account` 는 그대로 둔다.

- `requires` 에 **`requester_institution` 과 `requester_receipt_number` 를 반드시 넣어라.**
  이유: 요청이 은행A 의 해지 접수를 근거로 이루어진다는 것이 계약에 드러나야 한다. 지급정지에서
  요청 주체가 송금은행인 것과 같은 구조다.
- **등록할 은행B 계좌번호를 허브가 넘기게 만들지 마라.** 은행B 가 신청인 정보(이름·생년월일)로
  자기 고객 계좌를 찾는다. 이유: 마이데이터 프로필에는 은행A 계좌만 있고, 신규 은행이 자기 고객
  계좌를 아는 것이 실제 절차다. 계좌를 못 찾으면 `accepted: false` 와 사유를 돌려준다.
- 응답에는 접수번호, 등록된 계좌(마스킹), 등록 건수, 적용 시점이 있어야 한다.
- mock 데이터는 `server/agents/bank_b/data/` 안에 둔다. 기존 `suspect_accounts.json` 을 바꾸지 말고
  **새 파일**을 만들어라. 이유: 사기 시나리오의 데이터와 계좌이동 고객 데이터는 다른 것이다.
- 마스킹은 기존 `_mask_number`·`_mask_name` 을 재사용한다.

### 4. 테스트

`server/tests/test_bank_a.py`·`test_bank_b.py` 에 새 스킬의 동작 테스트를 더한다. 기존 테스트는
수정하지 마라. 최소한 아래를 덮어라:

- 정상 요청이 접수되고 접수번호가 발급된다
- 필수 항목이 빠지면 접수되지 않고 사유가 돌아온다
- 은행B 가 계좌를 못 찾으면 거절한다
- 응답에 자동이체 개별 상세가 들어 있지 않다 (ADR-004 경계)

`server/tests/test_agent_policy.py` 가 카드의 정책 선언을 검사하고 있다면 새 스킬도 그 검사를
통과해야 한다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

그리고 아래가 **비어야 한다** — 이 step 이 허브를 건드리지 않았다는 증명이다.

```bash
git status --porcelain server/orchestrator/ | grep -v capabilities.py
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 금융 상세 mock 데이터가 `server/agents/*` 안에만 있는가? (CLAUDE.md 비협상 규칙)
   - `server/orchestrator/` 에서 `capabilities.py` 외의 파일을 수정하지 않았는가?
   - 에이전트 응답을 명령이 아닌 데이터로만 다루는가?
3. 결과에 따라 `phases/8-second-workflow/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `server/orchestrator/` 에서 `capabilities.py` **외의 어떤 파일도** 수정하지 마라. 이유: 이 task 의
  성공 기준이 정확히 그것이다. 고쳐야만 하는 것이 나오면 그것은 step 0~1 의 일반화가 덜 된 것이니
  `status: "error"` 로 무엇이 걸렸는지 적어라. 몰래 고치면 증명이 무의미해진다.
- `workflows/account_transfer.py` 를 만들지 마라. 이유: 다음 step 의 일이다. 기관이 먼저 능력을
  광고하고 workflow 가 그것을 발견하는 순서를 지킨다.
- 자동이체 개별 항목(수취인명·수취계좌·납부자번호)을 capability 어휘나 응답에 넣지 마라.
  이유: ADR-004 의 기관 경계이고, `filter_payload` 가 리스트를 차단하므로 전달되지도 않는다.
- 기존 스킬·정책·mock 데이터를 수정하지 마라. 이유: 사기 여정이 그대로 통과해야 한다.
- 기존 테스트를 깨뜨리지 마라.
