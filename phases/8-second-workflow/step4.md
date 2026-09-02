# Step 4: diff-zero

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/adr/015-agent-delegation-network.md` — 마지막 문단이 이 step 의 합격선이다
- `/docs/AGENT_NETWORK_DESIGN.md` §4 "검증 기준 — 두 번째 workflow" — 검증 항목 4개가 여기 있다
- `/docs/DEVELOPMENT.md` — 전체 검증 기준
- `server/tests/test_journey.py` — **이 step 이 재사용할 픽스처와 여정 패턴이 전부 여기 있다.**
  특히 `client` 픽스처의 `fake_agent_llm` 주입, `_start_and_diagnose`, 등록·동의·위임장·디스패치를
  순서대로 밟는 방식을 정독하라.
- `server/tests/conftest.py` — 모든 테스트는 `tmp_path` 의 빈 DB 에서 시작한다
- `server/tests/test_discovery.py`, `server/tests/test_dispatch.py`
- `server/orchestrator/workflows/account_transfer.py` — 직전 step 이 만든 workflow
- `server/orchestrator/discovery.py`, `server/orchestrator/dispatch.py`
- `server/agents/bank_a/agent.py`·`server/agents/bank_b/agent.py` 의 새 스킬

## 배경

ADR-015 는 이 task 의 합격선을 이렇게 못박았다:

> 두 번째 workflow(계좌이동)를 추가해 **"workflow 파일과 에이전트 스킬·정책 추가만으로 다른 기관
> 조합이 발견·실행되고 `server/orchestrator/` 나머지 diff 가 0"** 을 검증 기준으로 삼는다.

지금까지의 step 이 그 조건을 만들었다. 이 step 은 **그것이 사실인지 증명한다.** 새 기능을 만드는
step 이 아니라 반증을 시도하는 step 이다. 증명이 실패하면 그 사실을 정확히 보고하는 것이 산출물이다.

## 작업

### 1. `server/tests/test_second_workflow.py`

`AGENT_NETWORK_DESIGN.md` §4 의 4개 항목을 덮는다. `test_journey.py` 의 픽스처와 여정 헬퍼를
재사용하라 — 같은 것을 다시 쓰지 마라.

**(1) 진단이 두 workflow 의 카드를 각각 만든다**
같은 프로필 하나에서 사기 카드와 계좌이동 카드가 **둘 다** 나오고 각 카드의 `workflow_id` 가
다르다는 것을 단언한다. 카드 순서가 실행마다 달라지지 않는 것도 확인하라.

**(2) 다른 기관 조합으로 발견된다**
`discovery.resolve(account_transfer, session_id=...)` 가 `terminate` 를 자동이체가 걸린 계좌의
은행에, `register` 를 `transfer_in_autopay` 를 광고하는 기관에 확정한다.
**같은 세션에서 `fraud_emergency` 를 resolve 한 결과와 (step_id → capability) 조합이 다르다**는
것을 단언하라. 이것이 "다른 기관 조합"의 내용이다.

**(3) 그 조합으로 A2A task 가 열리고 완료된다**
계좌이동 여정을 끝까지 돌린다: 진단 → 동의 → 위임장 → `advance()` → 두 step 완료.
- **동의에 선택지 값을 넣지 않는다.** `account_transfer` 는 `choice` 를 선언하지 않으므로 값 없이
  동의가 성립해야 한다. step 0 일반화의 핵심 증거다.
- 은행A 의 접수번호가 **은행B 요청에 중계되어** 들어갔는지 단언하라. 허브가 지어낸 값이 아니라
  앞 step 의 실제 응답에서 왔다는 것이 이 프로젝트의 주장이다.
- 자동이체 개별 상세(수취인·수취계좌)가 은행B 로 **나가지 않았다**는 것도 단언하라
  (`delegations` 의 `sent_fields` 또는 감사 기록으로 확인).

**(4) 기존 테스트가 수정 없이 통과한다**
이건 AC 의 `pytest -q` 가 증명한다. 별도 테스트를 쓰지 마라.

### 2. 한계는 검증하되 고치지 마라

한 세션에서 두 workflow 를 **동시에** 진행하는 것은 현재 동의 모델에서 불가능하다 —
`consent.grant_consent` 가 세션의 이전 동의를 철회하기 때문이다(활성 동의 1개). 순차 진행만
검증하라.

**동의 모델을 바꾸지 마라.** 이유: ADR-006 이 정한 범위이고, 다중 동시 동의는 승인 횟수와 위임장
범위를 다시 설계해야 하는 별개의 결정이다. 이 한계를 발견하면 테스트에 주석으로 남기고
`summary` 에 적어라.

### 3. diff 0 검증

step 2 가 찍어 둔 `baton/before-transfer` 태그 이후로 허브가 어떻게 변했는지 확인한다.

```bash
git diff --name-only baton/before-transfer HEAD -- server/orchestrator/
```

허용되는 것은 **정확히 두 개**다:
- `server/orchestrator/capabilities.py` — ADR-015 가 "규격 추가"로 허용
- `server/orchestrator/workflows/account_transfer.py` — 새 workflow 파일 자체

그 밖의 파일이 하나라도 나오면 **diff 0 이 아니다.** 그 경우 파일을 되돌리려 하지 말고, 무엇이
왜 바뀌어야 했는지를 `summary` 에 정확히 적어라. 그것이 이 task 가 알아내려던 사실이다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

그리고 아래 출력이 **비어야 한다**:

```bash
git diff --name-only baton/before-transfer HEAD -- server/orchestrator/ \
  | grep -v '^server/orchestrator/capabilities.py$' \
  | grep -v '^server/orchestrator/workflows/account_transfer.py$'
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 테스트가 소스 문자열을 grep 하는 대신 **행동**을 검증하는가? (이 저장소는 이전 리뷰에서
     소스 문자열 검사를 행동 테스트로 교체한 이력이 있다)
   - 에이전트 응답을 명령이 아닌 데이터로 다루는가?
   - CLAUDE.md 비협상 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/8-second-workflow/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`.
     **diff 검증 결과를 반드시 summary 에 넣어라** — 비었으면 "허브 diff 0 확인", 아니면 어떤
     파일이 왜 바뀌었는지.
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- diff 검증을 통과시키려고 `server/orchestrator/` 파일을 되돌리거나 수정하지 마라. 이유: 이 step 은
  사실을 확인하는 step 이다. 결과를 조작하면 task 전체가 무의미해진다. 바뀐 것이 있으면 그대로 두고
  보고하라.
- `git diff` 결과를 pytest 안에서 검사하지 마라. 이유: 테스트는 코드의 행동을 검증하는 것이고,
  저장소 이력 검사는 AC 커맨드의 몫이다.
- 기존 테스트 파일(`test_journey.py`·`test_dispatch.py`·`test_discovery.py`·`test_diagnosis.py`)을
  수정하지 마라. 이유: "수정 없이 통과한다"가 검증 항목 (4) 그 자체다. 수정해야만 통과한다면
  그것은 회귀이며 `status: "error"` 로 보고할 사실이다.
- 동의 모델(세션당 활성 동의 1개)을 바꾸지 마라. 이유: ADR-006 의 범위이고 별개의 결정이다.
- web 을 건드리지 마라. 이유: 화면은 다음 step 이 맡는다.
