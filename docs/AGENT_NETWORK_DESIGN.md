# Baton 에이전트 네트워크 설계 — Capability Discovery · A2A Task Lifecycle · 기관 정책

2026-09-02 확정. 결정의 배경과 근거는 `docs/adr/015-agent-delegation-network.md`, 구현 순서는 `phases/` 의 해당 task 를 따른다.
이 문서는 a2a-sdk **1.1.2**(A2A v1.0)에서 실제로 확인한 것만 표준으로 인용한다.

## 배경

phase 0~5 로 배포까지 끝난 코드는 구조적으로 이미 A2A 허브다. 그러나 화면은 "사기 대응 절차를 밟는 소비자 앱"으로
읽히고, `routing.PLAYBOOKS` 가 에이전트 이름을 하드코딩해 등록된 새 기관이 어떤 Task 에도 참여하지 못하며, A2A 를
단발 `message/send` RPC 로만 써서 기관이 "추가 확인이 필요하다"를 표준으로 말할 길이 없다. 제대로 된 MVP 의 핵심
가설 — **여러 금융기관의 협력이 필요한 하나의 사용자 업무를, 인증된 기관 Agent 들이 권한과 정책 아래 서로 발견·위임·
실행해서 끝까지 완료할 수 있다** — 를 증명하려면 세 gap 을 하나의 축으로 메워야 한다: Capability 기반 Discovery(#2)
→ A2A Task Lifecycle(#4) → 기관이 선언하는 정책(#3).

## 0. 표준이 주는 것 / Baton이 만드는 것

| 요소                | A2A 표준 (SDK에서 직접 확인)                                                                                                                                                                      | Baton 레이어 (우리가 설계)                                          |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| 카드 발견           | `.well-known/agent-card.json`, `A2ACardResolver`                                                                                                                                                  | 인증 기관 대조, URL 일치, **정책 선언 필수**                        |
| 능력 표현           | `AgentSkill{id, name, description, tags, examples, input/output_modes}` — **id는 에이전트 로컬**, 전역 어휘 없음                                                                                  | **capability 어휘 규격** — Baton이 skill id를 공개 규격으로 정함    |
| 레지스트리·탐색     | **표준 아님.** [Discussion #741](https://github.com/a2aproject/A2A/discussions/741) 제안 단계                                                                                                     | `find_by_capability()` + 바인딩 규칙                                |
| 정책 선언           | `AgentExtension{uri, description, required, params}` — data-only 확장 메커니즘, `find_extension_by_uri()`                                                                                         | 확장 URI·`params` 스키마·등록 검증·중계 시 강제                     |
| Task 상태           | 8개(`SUBMITTED/WORKING/COMPLETED/FAILED/CANCELED/INPUT_REQUIRED/REJECTED/AUTH_REQUIRED`), terminal 4·interrupted 2, **같은 `task_id`로 message/send하면 재개**, terminal이면 `InvalidParamsError` | Work 상태 매핑, 인박스, 웨이브 재개                                 |
| input-required 내용 | `status.message` — 형식은 자유                                                                                                                                                                    | `{needs: {fields, purpose}}` 봉투 + **정책의 optional 목록과 대조** |
| 결과 전달           | `Artifact` — 스펙 3.7 *"Messages SHOULD NOT be used to deliver task outputs"*                                                                                                                     | `{skill_id, status, data}` 봉투를 artifact에                        |
| 동의·위임장         | **없음** (AP2는 별도 프로토콜)                                                                                                                                                                    | consent / mandate / minimize 그대로                                 |
| 기관 간 중계        | **없음**                                                                                                                                                                                          | step 선언 + 정책 `shares` 검사                                      |
| 감사                | **없음** (Traceability 확장은 별도)                                                                                                                                                               | audit                                                               |

SDK 세부 사실 몇 개는 설계를 가릅니다:

- `TaskUpdater(event_queue, task_id, context_id)` — `submit / start_work / requires_input / requires_auth / complete / failed / reject / add_artifact`
- 재개 시 `TaskManager.update_with_message`가 이전 `status.message`를 `history`로 옮기고 새 메시지를 붙임 → executor는 `context.current_task.history`에서 **이전 요청 봉투를 복원**할 수 있음
- 클라이언트 blocking `send_message`는 **terminal 또는 interrupted에서 반환** → `StreamResponse.task.status.state`로 분기
- `A2A-Extensions` 헤더는 `ClientCallContext(service_parameters={...})`로 실림, 서버는 `RequestContext.requested_extensions`로 읽음 (data-only 확장은 헤더 없이 카드만 읽으면 됨)
- **`AUTH_REQUIRED`는 쓰지 않습니다.** 스펙 정의가 "authentication"이고 우리 동의·위임은 인가(authorization)라 `INPUT_REQUIRED`가 맞습니다.
- 현재 코드는 `executor.py`가 `new_data_message` 1건으로 끝나고 `a2a_client.py`가 첫 message의 data part만 읽습니다 — **Task를 만든 적이 없습니다.** 여기가 #4의 출발점입니다.

## 1. 새로 생기는 개념 세 개

### Capability 어휘 (`server/orchestrator/capabilities.py`)

마이데이터가 은행마다 다른 API를 허용하지 않고 표준 API를 구현하게 하듯, **Baton이 skill id를 공개 규격으로 정하고 기관은 그 id로 광고합니다.** tags 매핑 같은 간접층을 두지 않는 이유는 규제 레지스트리에서는 "같은 일을 다른 이름으로" 자체가 허용되지 않기 때문입니다.

```python
CAPABILITIES = {
    "file_relief_claim":            Capability(fields_vocab={...}, receipt_key="receipt_number", result_type="filing"),
    "suspend_fraud_account":        Capability(..., receipt_key="receipt_number", result_type="filing"),
    "draft_relief_application":     Capability(..., receipt_key=None, result_type="draft_received"),
    "register_identity_theft_block":Capability(..., receipt_key="registration_number", result_type="registration"),
}
```

지금 `dispatch.py`의 `RECEIPT_KEYS`·`RESULT_TYPES`가 agent_id 기준인데, 여기로 옮겨 **capability 기준**이 됩니다. 필드 어휘(`victim_name`, `fraud_account.bank`…)도 여기서 정의해 정책 검증의 기준이 됩니다.

### Workflow 정의 (`server/orchestrator/workflows/fraud_emergency.py`)

현재 `routing.PLAYBOOKS` + `claim.build_payloads` + `dispatch`의 중계·시한 상수 + `diagnosis`의 신호 규칙이 **네 파일에 흩어진 것**을 한 파일로 모읍니다. 에이전트 이름은 어디에도 없습니다.

```python
WORKFLOW = WorkflowDef(
    id="fraud_emergency",
    trigger=detect_fraud_transfer,          # profile → DiagnosisCard | None (현 diagnosis._flag)
    steps=(
        Step(id="relief_claim",  capability="file_relief_claim",
             bind=Bind.profile_institution(),          # 사용자 송금은행
             reason="…법 제3조제1항…",
             payload=build_relief_claim_payload,       # 현 claim._bank_a
             deadline_spec="T1"),
        Step(id="relief_draft",  capability="draft_relief_application",
             bind=Bind.any(), reason="…", payload=build_draft_payload),
        Step(id="identity_block", capability="register_identity_theft_block",
             bind=Bind.any(), structured_only=True, reason="…", payload=build_block_payload),
        Step(id="suspend",       capability="suspend_fraud_account",
             bind=Bind.from_reply("relief_claim", "fraud_account.bank"),   # ← 발견이 실행 중에 일어남
             depends_on="relief_claim",
             relay=Relay(from_step="relief_claim",
                         fields={"receipt_number": "requester_receipt_number",
                                 "fraud_account.bank": "target_account.bank",
                                 "fraud_account.account_number": "target_account.account_number"}),
             reason="…법 제3조제4항…", payload=build_suspend_payload),
    ),
)
```

`depends_on`이 agent_id가 아니라 **step id**입니다. `bind`가 세 종류입니다:

| bind                     | 의미                                                           | 예                                                         |
| ------------------------ | -------------------------------------------------------------- | ---------------------------------------------------------- |
| `profile_institution()`  | 마이데이터 프로필의 기관                                       | 송금은행                                                   |
| `from_reply(step, path)` | **앞 step 응답 값으로 기관 결정**                              | 입금은행 — 은행A가 "사기계좌는 은행B"라고 답한 뒤에야 찾음 |
| `any()`                  | 그 capability를 광고하는 인증 기관 (복수면 `ambiguous`로 미결) | 금감원·명의보호                                            |

`from_reply`가 핵심입니다. 지금은 은행B가 처음부터 박혀 있지만, 이 설계에서는 **은행A 응답을 받은 뒤 레지스트리에서 그 기관을 찾습니다.** 발견이 진짜로 실행 중에 일어나고, 심사자에게 "은행A가 답하자 허브가 은행B를 찾아냈다"가 보입니다.

### 정책 확장 (`server/orchestrator/policy.py` + `server/agents/common/policy.py`)

A2A data-only 확장입니다. URI는 우리가 정합니다(스펙이 요구하는 건 URI + params 스키마 + 버전).

```json
{
  "uri": "https://baton.dev/ext/data-policy/v1",
  "required": false,
  "params": {
    "skills": {
      "file_relief_claim": {
        "requires": ["victim_name", "victim_birth_date", "victim_contact", "damage_detail", "claim_reason",
                     "damage_transfer.occurred_at", "damage_transfer.amount_krw"],
        "optional": ["victim_address"],
        "purpose": "피해구제 신청 접수 (법 제3조제1항)"
      }
    },
    "shares": {
      "receipt_number":              {"to": ["*"]},
      "fraud_account.bank":          {"to": ["*"],    "purpose": ["suspension"]},
      "fraud_account.account_number":{"to": ["bank"], "purpose": ["suspension"]}
    }
  }
}
```

세 축이 각각 지금 코드의 무엇을 대체하는지:

| 정책 필드           | 대체하는 것                                   | 강제 지점                                                                             |
| ------------------- | --------------------------------------------- | ------------------------------------------------------------------------------------- |
| `skills.*.requires` | `minimize.AGENT_FIELD_SCOPES` (허브 하드코딩) | 최소화 교집합의 한쪽 축, 동의 카드의 필드 목록                                        |
| `skills.*.optional` | (없음)                                        | **input-required가 요구할 수 있는 필드의 상한** — 선언 밖 필드를 요구하면 허브가 거부 |
| `shares`            | `dispatch.RELAYED_FIELDS` (허브 하드코딩)     | 중계 직전 — 소스 기관이 그 필드를 그 대상 유형에 넘겨도 된다고 선언했는가             |

`required: false`인 이유는 data-only 확장은 스펙상 required로 표시하지 말라고 돼 있어서입니다. 대신 **Baton 등록 심사가 확장 부재를 거부**합니다 (`policy_missing`). 표준은 선택, 레지스트리는 필수 — 이 구분이 "표준에 없는 걸 표준인 척하지 않는" 지점입니다.

## 2. End-to-end 흐름

각 단계 오른쪽에 **[표준]** / **[Baton]**을 표시했습니다.

```
① 진단
   diagnosis.run(session) → 등록된 workflow들의 trigger를 돌림              [Baton]
   → fraud_emergency 트리거 성립 → Work(diagnosis, workflow_id)
   audit: DIAGNOSED{workflow_id}

② 발견 (GET /consent-card)
   discovery.resolve(workflow, session, replies={})                          [Baton]
   ├ relief_claim:  find_by_capability("file_relief_claim", institution=profile) → bank-a
   ├ relief_draft:  find_by_capability("draft_relief_application")           → fss-relief
   ├ identity_block: find_by_capability("register_identity_theft_block")     → credit-guard | not_found
   └ suspend:       bind=from_reply → "은행A 응답 후 결정"으로 미결(pending)
   각 확정 에이전트의 policy.skills[cap].requires → 동의 카드 필드            [Baton, 값은 카드 확장에서]
   audit: ROUTED{resolved, pending, skipped}

③ 동의 (POST /consent)  scope = {agents, grants{agent:[cap]}, fields{agent: requires}}   [Baton]
④ 위임장 (POST /mandate) grants 그대로                                        [Baton]

⑤ 실행 (POST /dispatch) → session.execution_state=running → advance()
   advance(): "실행 가능한 step" = 의존 step이 COMPLETED이고 bind가 확정되는 것
   ┌ wave 0 (gather) ────────────────────────────────────────────────────────
   │ 각 step: consent ✓ → mandate ✓ → minimize(requires ∩ consent.fields)   [Baton]
   │   → a2a_client.open_task(agent, cap, payload)                           [표준: message/send, blocking]
   │       요청 = Message{parts:[data{skill_id, payload}]}
   │       응답 = Task{status.state, artifacts}
   │
   │ bank-a      → COMPLETED, artifact data{accepted, receipt_number, fraud_account…}
   │              Work FILED, delegations.a2a_task_id 저장, T1 시한 Work        [Baton]
   │ fss-relief  → COMPLETED
   │ credit-guard→ INPUT_REQUIRED, status.message data{needs:{fields:[…], purpose}}  [표준 상태 / Baton 봉투]
   │              허브: needs.fields ⊆ policy.optional[cap] 검증 — 아니면 REJECT      [Baton]
   │              Work AWAITING_INPUT, inbox{type:input_required, work_id, needs}
   │              audit: INPUT_REQUESTED
   └──────────────────────────────────────────────────────────────────────────
   ┌ wave 1 ──────────────────────────────────────────────────────────────────
   │ suspend: bind 확정 = bank-a artifact의 fraud_account.bank                [Baton]
   │   → find_by_capability("suspend_fraud_account", institution=그 값) → bank-b
   │   audit: AGENT_DISCOVERED{step, agent, bound_by}
   │   relay 필드마다 bank-a policy.shares 검사 → 없으면 POLICY_BLOCKED          [Baton]
   │   consent 검사: bank-b가 동의 범위에 있나? — ②에서 pending이었으므로
   │     동의 scope에 "suspend step: 은행A가 지목하는 입금은행" 항목으로 미리 포함  [Baton, 설계 결정 ※]
   │   → open_task → COMPLETED → FILED
   └──────────────────────────────────────────────────────────────────────────
   credit-guard가 AWAITING_INPUT이므로 advance()는 여기서 멈춤
   session.execution_state = waiting_input

⑥ 사용자 승인 (POST /works/{id}/resume {approve:true})
   consent.extend(session, agent, fields=needs.fields) → audit CONSENT_EXTENDED   [Baton]
   minimize(needs.fields ∩ policy.optional ∩ extended consent)                   [Baton]
   a2a_client.resume_task(task_id, payload)                                      [표준: 같은 task_id로 message/send]
   → 에이전트 executor: context.current_task.history에서 이전 봉투 복원 + 새 payload 병합
   → COMPLETED → Work FILED, audit TASK_RESUMED
   advance() 재호출 → 남은 step 없음 → session completed

⑦ 감사·화면
   delegations 테이블의 a2a_task_id로 각 단계 펼쳐보기: 보낸 필드, 차단 필드, task 상태 전이, artifact
```

**※ pending step의 동의** — 역할 단위 사전 동의 (a)로 확정. §6 참조.

## 3. 모듈별 변경

| 파일                         | 현재                                       | 변경                                                                                                                                                                                 |
| ---------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `routing.py`                 | `PLAYBOOKS[situation]` agent_id 하드코딩   | **삭제** → `discovery.py`로 대체                                                                                                                                                     |
| **`discovery.py`** (신규)    | —                                          | `resolve(workflow, session, replies) → Resolution{resolved, pending, skipped}`; `bind` 해석                                                                                          |
| **`workflows/`** (신규)      | —                                          | `WorkflowDef/Step/Bind/Relay` 타입 + `fraud_emergency.py`; `registry_of_workflows()`                                                                                                 |
| **`capabilities.py`** (신규) | —                                          | capability 규격·필드 어휘·receipt_key·result_type                                                                                                                                    |
| **`policy.py`** (신규)       | —                                          | 확장 URI, params 스키마 검증, `requires/optional/shares` 조회                                                                                                                        |
| `registry.py`                | path 화이트리스트, skills만 저장           | `find_by_capability(cap, institution=None)`; 카드에서 정책 확장 파싱·검증·저장; 화이트리스트를 **경로 → 인증 기관명 목록**(설정 파일)으로, 기관명은 카드 `provider.organization`에서 |
| `minimize.py`                | `AGENT_FIELD_SCOPES`                       | 상수 삭제, `filter_payload(payload, *, requires, consent_fields)`                                                                                                                    |
| `consent.py`                 | `build_consent_scope(selections)`          | `build_consent_scope(resolution)` — 필드는 정책에서; **`extend_consent()`** 신규                                                                                                     |
| `claim.py`                   | agent_id 분기                              | **삭제** → payload builder는 workflow step 소유                                                                                                                                      |
| `dispatch.py`                | `dispatch_all` 단발 gather; 중계·시한 상수 | **`advance(session)` 상태 기계**; 중계는 `step.relay` + `policy.shares`; INPUT_REQUIRED 분기                                                                                         |
| `a2a_client.py`              | `send_skill_request` 단발, message만 읽음  | `open_task / resume_task / get_task`; `Task.artifacts`에서 봉투; `status.message`에서 needs; `A2A-Extensions` 헤더                                                                   |
| `agents/common/executor.py`  | `new_data_message` 1건                     | `TaskUpdater` 사용; `handle()`이 `dict \| NeedsInput` 반환; 재개 시 history에서 이전 payload 복원해 `handle(skill, payload, prior)`                                                  |
| `agents/common/card.py`      | extensions 없음                            | `extensions=[policy_extension(...)]`, `provider`                                                                                                                                     |
| `agents/*/agent.py`          | `REQUIRED_*` 로컬 상수                     | 정책 선언(requires=현 REQUIRED, shares); 하나는 `NeedsInput` 반환                                                                                                                    |
| `work.py`                    | 6개 상태                                   | `AWAITING_INPUT` + 전이(`IN_PROGRESS→AWAITING_INPUT→IN_PROGRESS/FILED/FAILED`)                                                                                                       |
| `db.py`                      | —                                          | `delegations(work_id, step_id, agent_id, a2a_task_id, a2a_context_id, state, sent_fields, needs)`; `agents.policy`; `works.workflow_id`                                              |
| `session.py`                 | idle/running/completed/failed              | `waiting_input` 추가; `acquire`가 waiting에서도 재진입 허용                                                                                                                          |
| `diagnosis.py`               | 사기 신호 하드코딩                         | 등록된 workflow의 `trigger` 순회 → 카드 목록                                                                                                                                         |
| `main.py`                    | `/consent-card?situation` 등               | `workflow_id` 기반; **`POST /works/{id}/resume`**; inbox `input_required`; `/dispatch`가 `advance()` 호출                                                                            |
| `audit.py`                   | 20종                                       | `+ AGENT_DISCOVERED, DISCOVERY_PENDING, POLICY_BLOCKED, INPUT_REQUESTED, INPUT_REJECTED, CONSENT_EXTENDED, TASK_RESUMED, TASK_STATE_CHANGED`                                         |
| web                          | —                                          | `InputRequestCard`(needs·purpose·승인), Inbox 타입, ConsentCard에 "기관 선언" 출처 표시, ActivityPanel에 task 상태·펼쳐보기, `api.resumeWork`                                        |

## 4. 검증 기준 — 두 번째 workflow

`workflows/account_transfer.py` 한 파일 + `bank_a/agent.py`·`bank_b/agent.py`에 스킬·정책 추가 + `capabilities.py`에 capability 2개 등록. **`server/orchestrator/` 나머지 파일의 diff가 0**이어야 합니다.

테스트 `test_second_workflow.py`:
1. `diagnosis.run()`이 프로필에서 두 workflow의 카드를 각각 만든다
2. `discovery.resolve(account_transfer)`가 은행A·은행B를 **다른 capability 조합**으로 발견한다 (`transfer_out_autopay` / `transfer_in_autopay`)
3. `advance()`가 그 조합으로 A2A task를 열고 완료한다 (dummy agent로)
4. 기존 `test_dispatch`·`test_routing`(→`test_discovery`)·`test_journey`가 수정 없이 통과한다

여기서 `capabilities.py` 수정이 필요한 건 "규격 추가"라 허용 범위로 봅니다 — 마이데이터가 새 API를 규격에 추가하는 것과 같습니다. 이걸 데이터 파일(YAML)로 빼면 코드 수정 0이 되지만, 타입 안전성을 잃어서 저는 Python 모듈 유지를 추천합니다.

## 5. 트레이드오프

- **가장 큰 변경은 `dispatch` 상태 기계다.** 단발 `gather` 의 단순함을 잃고, `advance()` 가 "무엇을 실행할 수 있는가"를 매번
  계산한다. 재개 없이는 `INPUT_REQUIRED` 가 성립하지 않아 피할 수 없다.
- **`InMemoryTaskStore`** — 에이전트 쪽 task 가 프로세스 메모리에 있어 서버 재시작 시 재개 불가. 데모는 단일 컨테이너라
  허용하되 기능명세서에 명시한다. 허브 쪽 `delegations` 테이블은 SQLite 라 남는다.
- **capability 어휘를 Baton 이 정한다** — "열린 생태계"보다 "규제 표준"에 가까운 선택이다. 마이데이터가 은행별 API 가
  아니라 표준 API 를 구현하게 하는 것과 같은 모델이며, 기획서에서 이 선택을 명시적으로 방어한다.
- **정책의 진위는 검증 불가** — 등록 심사(신원 확인) + 사후 감사가 담당한다. ADR-013 이 인정한 한계와 같다.

## 6. 확정된 결정 (2026-09-02)

### pending step 의 동의 — (a) 역할 단위 사전 동의

`bind=from_reply` 로 기관이 실행 중에 확정되는 step 은 동의 카드에 **역할 + 목적 + 전달 필드 범위**로 미리 올린다.
예: "은행A 가 확인한 수취은행에게 지급정지 요청 — 전달: 요청 주체 접수번호, 대상 계좌". 사용자는 "아무 기관"이 아니라
**정해진 역할을 수행하는 인증 기관**에 한정해 위임한다. 실제 기관이 확정되는 순간 허브는 그 기관의 등록 상태·capability·
정책(`shares` 수신 자격 포함)을 다시 검증하고 `AGENT_DISCOVERED{step, agent, bound_by}` 로 감사에 남긴다.
골든타임 시나리오에서 추가 승인을 한 번 더 요구하면 UX 가 끊기므로 (b) 는 택하지 않는다. 승인은 2회를 유지한다.

### `INPUT_REQUIRED` 를 내는 에이전트 — 명의보호(credit-guard)

정상 플로우에서 반드시 한 번 발생시켜 A2A 가 단발 RPC 가 아니라 Task lifecycle 임을 보인다. 억지로 optional 필드를
요구하지 않고 **실제 업무상 추가 확인이 필요한 조건**을 만든다(조건의 구체적 내용은 에이전트 소관 — step 설계에서
확정). 요구 필드는 정책의 `optional` 안에 있어야 하며, `INPUT_REQUIRED → 사용자 추가 동의/입력 → 같은 task_id 로
resume → COMPLETED` 가 UI(인박스·타임라인 펼쳐보기)와 audit(`INPUT_REQUESTED`, `CONSENT_EXTENDED`, `TASK_RESUMED`)
양쪽에 그대로 보여야 한다.
