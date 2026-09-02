# Step 3: transfer-workflow

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/AGENT_NETWORK_DESIGN.md` §1 "Workflow 정의", §4 "검증 기준 — 두 번째 workflow"
- `/docs/adr/014-wave-dispatch-relay.md` — 웨이브 병렬과 허브 중계
- `server/orchestrator/workflows/__init__.py` — `WorkflowDef`·`Step`·`Bind`·`Relay`·`Choice`·
  `UserTask`·`PayloadContext`·`validate`. **이 파일을 수정하지 않고** 새 workflow 가 성립해야 한다.
- `server/orchestrator/workflows/fraud_emergency.py` — 따라야 할 본보기. trigger·step 선언·payload
  builder·`relay` 가 전부 여기 있다.
- `server/orchestrator/capabilities.py` — 직전 step 이 `transfer_out_autopay`·`transfer_in_autopay`
  를 추가했다. 필드 어휘를 여기서 확인하라.
- `server/agents/bank_a/agent.py`·`server/agents/bank_b/agent.py` 의 새 스킬 `POLICY` 선언 —
  payload 가 만족시켜야 할 `requires` 가 여기 있다.
- `server/orchestrator/discovery.py` — `Bind` 해석 방식
- `server/mydata/data/bank_transactions.json` — trigger 가 읽을 원본 데이터의 모양
- `server/orchestrator/profile.py` 의 `load_profile` — trigger 에 넘어오는 dict 구조

## 배경

이 task 의 성공 기준은 **`workflows/account_transfer.py` 한 파일을 추가하는 것만으로 다른 기관 조합이
발견·실행되고 `server/orchestrator/` 나머지 파일의 diff 가 0** 인 것이다. 직전 step 들이 그 조건을
만들어 놨다:

- step 0 이 `PayloadContext` 를 업무 중립으로 만들고 workflow 등록을 **디렉토리 자동 발견**으로
  바꿨다 → `workflows/__init__.py` 에 import 를 추가할 필요가 없다.
- step 1 이 진단을 workflow 순회로 바꿨다 → 새 trigger 가 자동으로 진단에 참여한다.
- step 2 가 은행A·은행B 에 새 능력을 광고시켰다 → capability 로 발견된다.

그래서 이 step 은 **파일 하나만 만든다.** 다른 파일을 고쳐야 하는 상황이 오면 그것은 앞 step 의
일반화가 덜 된 것이므로 고치지 말고 `status: "error"` 로 보고하라.

## 작업

`server/orchestrator/workflows/account_transfer.py` 하나를 만든다.

### trigger

```python
def detect_transferable_autopays(stored: dict) -> dict | None:
    """저장 프로필에서 다른 은행으로 옮길 수 있는 자동이체를 찾는다. 없으면 None."""
```

- 프로필의 `transactions` 에서 **출금(`trans_type == "02"`)이면서 `trans_class` 가 `"자동이체"`** 인
  건을 모은다. 같은 `trans_memo` 는 매달 반복되므로 **memo 단위로 묶어** 건수를 센다.
- 상수(`"02"`, `"자동이체"`)는 이 파일 안에 스스로 정의한다. **`fraud_emergency` 에서 import 하지
  마라.** 이유: workflow 끼리 결합되면 갈아끼울 수 있다는 이 task 의 주장이 무너진다.
- 성립 기준은 2건 이상으로 둔다. 1건이면 옮길 유인이 약하다.
- 돌려주는 카드는 step 1 이 정한 공통 키를 반드시 포함한다: `title`·`summary`·`actionable`.
  (`workflow_id` 는 허브가 채운다.) 그 밖에 화면과 payload 가 쓸 값을 자유롭게 넣어라 —
  최소한 자동이체 건수, 월 합계 금액, 항목별 이름·금액 목록, 출금계좌 정보가 필요하다.
- **이 카드는 사기 카드와 동시에 성립한다.** 같은 프로필에 이상거래도 있고 자동이체도 있기
  때문이다. 그것이 정상이며 step 1 이 진단을 카드 목록으로 바꾼 이유다.

### WORKFLOW 선언

```python
WORKFLOW = WorkflowDef(
    id="account_transfer",
    title="자동이체 출금계좌 이동",
    trigger=detect_transferable_autopays,
    steps=( ... ),
)
```

- `choice` 를 선언하지 마라(기본값 `None`). 이유: 계좌이동에는 사용자에게 물을 것이 없다.
  **선택지가 없는 workflow 가 하나 있는 것이 step 0 일반화의 증거다.**
- `user_tasks` 도 선언하지 마라(기본값 `()`). 경찰 신고 같은 사용자 직접 업무가 없다.

step 2개를 선언한다.

**step `terminate`** — 기존 은행에서 자동이체 출금을 해지한다.
- `capability="transfer_out_autopay"`
- `bind=Bind.profile_institution()` — 자동이체가 걸려 있는 계좌의 은행이다.
- `reason` 은 왜 이 기관이어야 하는지를 사용자가 읽을 문장으로 쓴다. 동의 카드에 그대로 나간다.

**step `register`** — 새 은행에 자동이체를 등록한다.
- `capability="transfer_in_autopay"`
- `bind=Bind.any()` — 이 능력을 광고하는 인증 기관을 찾는다. 기관 이름을 쓰지 마라.
- `depends_on="terminate"`
- `relay=Relay(from_step="terminate", institution_to="requester_institution", fields={...})`
  — 은행A 의 접수번호와 자동이체 **요약 스칼라**를 은행B 의 필드 이름으로 옮긴다. 은행A 의
  `POLICY.shares` 가 그 필드를 `transfer_in_autopay` 에 넘기도록 선언해 놓았는지 확인하라.
- `deadline_spec` 은 두지 마라. 계좌이동은 법정 시한이 있는 긴급 절차가 아니다.

### payload builder 2개

```python
def build_terminate_payload(ctx: PayloadContext) -> dict: ...
def build_register_payload(ctx: PayloadContext) -> dict: ...
```

- `ctx.profile` 에서 신청인 정보와 출금계좌를, `ctx.diagnosis` 에서 trigger 가 만든 카드 값을 읽는다.
- `ctx.choice` 는 `None` 이다. **읽지 마라.**
- 반환 dict 의 잎 경로가 각 기관 `POLICY` 의 `requires` 를 만족해야 한다. 만족하지 못하면 기관이
  접수를 거절하고 workflow 가 끝나지 않는다.
- **값이 `list` 인 필드를 payload 에 넣지 마라.** `minimize.filter_payload` 가 `CONTAINER_TYPES`
  (list·tuple·set)를 차단하므로 전달되지 않는다. 건수·합계 같은 스칼라만 넣어라.
- `register` 의 payload 에 은행A 접수번호나 기관명을 직접 넣지 마라. 그것은 `relay` 가 실행 시점에
  채운다. 이유: 앞 step 의 실제 응답에서 와야 중계라는 것이 증명된다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

그리고 아래가 `server/orchestrator/workflows/account_transfer.py` **한 줄만** 출력해야 한다.

```bash
git status --porcelain server/orchestrator/
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 새 파일에 에이전트 이름(`bank_a`·`bank_b`·"은행A"·"은행B")이 **하나도** 없는가?
     `grep -nE "bank_|은행A|은행B" server/orchestrator/workflows/account_transfer.py` 가 비어야 한다.
   - `fraud_emergency` 를 import 하지 않았는가?
   - ADR 기술 스택을 벗어나지 않았는가?
3. 결과에 따라 `phases/8-second-workflow/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `server/orchestrator/` 에서 이 새 파일 **외의 어떤 파일도** 수정하지 마라. `capabilities.py` 도
  포함이다(직전 step 이 이미 어휘를 넣었다). 이유: 이 step 의 존재 이유가 정확히 "한 파일만
  추가하면 되는가"의 검증이다. 고쳐야만 하는 것이 있으면 고치지 말고 `status: "error"` 에
  **무엇이 왜 걸렸는지** 적어라. 그 보고가 이 task 의 결과물이다.
- workflow 안에 기관 이름을 쓰지 마라. 이유: capability 로 발견한다는 ADR-015 의 핵심이다.
- `fraud_emergency` 의 상수·함수를 import 하지 마라. 이유: workflow 끼리 결합되면 갈아끼울 수
  있다는 주장이 무너진다. 필요한 상수는 이 파일에 다시 정의하라.
- 테스트를 이 step 에서 쓰지 마라. 이유: 다음 step 이 검증 테스트를 전담한다. 여기서 급히 쓴
  테스트가 다음 step 의 설계를 제약한다.
- 기존 테스트를 깨뜨리지 마라. 특히 `test_journey.py`·`test_diagnosis.py` 는 새 workflow 가 진단에
  참여한 뒤에도 통과해야 한다.
