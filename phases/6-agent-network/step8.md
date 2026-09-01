# Step 8: journey-e2e

앞선 8개 step 이 각자 자기 모듈을 증명했다. 이 step 은 **그것들이 하나의 흐름으로 이어지는지**와
**공격 경로가 실제로 막히는지**를 증명한다. 새 기능을 만들지 않는다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — **비협상 규칙 전부.** 이 step 의 테스트가 각 규칙의 증명이다
- `/docs/AGENT_NETWORK_DESIGN.md` — **§2 End-to-end 흐름 ①~⑦. 이 순서가 `test_journey` 의 골격이다**
- `/docs/adr/015-agent-delegation-network.md`
- `/docs/PRD.md` — 「심사자 여정」
- `/docs/DEVELOPMENT.md` — 「검증 기준」의 전체 검증 커맨드
- `/server/tests/test_journey.py` — 지금의 여정 테스트 (전면 재작성 대상)
- `/server/tests/test_guards_attacks.py` — 지금의 공격 반증 테스트 (확장 대상)
- **이전 step 산출물 전부**: `capabilities.py`, `policy.py`, `registry.py`, `a2a_client.py`,
  `agents/common/executor.py`, `workflows/`, `discovery.py`, `consent.py`, `mandate.py`,
  `minimize.py`, `dispatch.py`(`advance`·`resume`), `main.py`, `db.py`(`delegations`)

## 작업

### 1) `server/tests/test_journey.py` — 전면 재작성

설계 문서 §2 의 ①~⑦ 을 순서대로 통과하는 단일 여정 테스트를 만든다.
실제 앱(`server.run.create_root_app()` + `httpx.ASGITransport`)으로 HTTP 를 태우고,
LLM 호출은 기존 테스트가 쓰는 방식으로 대체한다(유료 호출 금지 — `live` 마커가 아닌 한).

| 단계 | 확인할 것 |
|---|---|
| ① 진단 | `POST /diagnosis` → 카드에 `workflow_id == "fraud_emergency"`, Work `DIAGNOSED`, audit `DIAGNOSED` |
| ② 발견 | `GET /consent-card` → `relief_claim`·`relief_draft` 는 resolved, `identity_block` 은 `not_found`(credit-guard 미등록), **`suspend` 는 `binding == "pending"` 이고 `role` 이 있다**. audit `ROUTED`·`DISCOVERY_PENDING` |
| ②' 등록 | 기업 콘솔 경로로 credit-guard 등록 → 다시 `GET /consent-card` 하면 `identity_block` 이 resolved 다. **등록의 효과가 눈에 보인다** (ADR-011·013) |
| ②'' 필드 출처 | resolved step 의 `fields` 가 **그 기관의 카드 정책 `requires` 와 같다**(허브 상수가 아니다) |
| ③ 동의 | `POST /consent` → audit `CONSENT_GRANTED`, scope 가 카드와 같다 |
| ④ 위임장 | `POST /mandate` → `grants` 가 `{step_id: capability}` |
| ⑤ 실행 | `POST /dispatch` → 웨이브 0 에서 3건이 동시에 나가고, 은행A 접수 후 웨이브 1 에서 `suspend` 가 나간다 |
| ⑤' 실행 중 발견 | audit `AGENT_DISCOVERED{step_id: "suspend", agent_id: "bank-b", bound_by: "from_reply:relief_claim.fraud_account.bank"}` |
| ⑤'' 중계 | audit `RELAY_STARTED` 의 `carried` 가 실제 중계 필드이고, `requester_institution` 이 **레지스트리 institution** 값이다 |
| ⑤''' 멈춤 | credit-guard 가 `INPUT_REQUIRED` → Work `AWAITING_INPUT`, audit `INPUT_REQUESTED`, `execution_state == "waiting_input"` |
| ⑥ 재개 | 인박스에 `input_required` → `POST /works/{id}/resume {"approve": true}` → audit `CONSENT_EXTENDED`·`TASK_RESUMED`, Work `FILED`, `execution_state == "completed"` |
| ⑦ 감사 | `delegations` 4행이 모두 `completed` 이고 `a2a_task_id` 가 있다. 각 행의 `sent_fields` 가 **동의 scope 의 그 step 필드에 포함된다** |

추가로 확인할 것:

- **전 여정에서 `AUTH_REQUIRED` 가 한 번도 나오지 않는다.**
- 각 위임의 `sent_fields` 에 그 기관의 `requires` 밖 경로가 하나도 없다.
- 주민등록번호가 **credit-guard 이외의 어느 delegation `sent_fields` 에도 없다.**
- 사기계좌 번호가 API 응답(`/works`, `/inbox`)에 나오지 않는다.
- 최종 상태에서 T1 시한 Work 가 존재한다.

### 2) `server/tests/test_guards_attacks.py` — 확장

기존 반증을 유지하고 이번 task 가 만든 안전장치의 반증을 추가한다.
**각 항목은 "막혔다"뿐 아니라 "그 데이터가 실제로 나가지 않았다"까지 확인하라.**

- **정책 없는 카드 등록** → `policy_missing` 거부, audit 에 남는다
- **어휘 밖 필드를 `requires` 에 적은 카드** → `field_out_of_vocab` 거부
- **광고한 capability 를 정책에서 뺀 카드** → `policy_missing` 거부
- **`shares` 선언 없는 필드 중계 시도** → `POLICY_BLOCKED`, 타깃 payload 에 그 필드가 없다
- **`shares.to` 가 다른 capability 만 허용하는 필드** → 그 capability 가 아닌 step 으로는 중계되지 않는다
- **정책 `optional` 밖 필드를 `INPUT_REQUIRED` 로 요구** → `INPUT_REJECTED`, 그 필드가 나가지 않는다
- **응답이 미등록 기관을 지목** → 발견 실패, 위임이 나가지 않는다
- **동의 범위 밖 step 으로 위임 시도** → `step_out_of_scope`, 요청이 나가지 않는다
- **동의 카드의 기관과 다른 기관으로 resolved step 위임 시도** → `agent_mismatch`
- **철회된 동의 / 만료된 위임장으로 `advance()`·`resume()`** → 아무것도 나가지 않는다
- **다른 세션의 위임장으로 재개** → `session_mismatch`
- **에이전트 응답의 자유 텍스트가 허브의 다음 행동을 바꾸지 못한다** — 응답에 `"next_action"`·
  `"call_agent"` 같은 필드를 넣어도 웨이브 구성과 위임 대상이 달라지지 않는다
- **브로드캐스트 부재** — `registry.list_agents()` 결과가 위임 대상이 되는 경로가 없다

### 3) 정리

- 죽은 코드 확인: `routing.py`·`claim.py` 가 없고, `AGENT_FIELD_SCOPES`·`RELAYED_FIELDS`·
  `RECEIPT_KEYS`·`RESULT_TYPES`·`PLAYBOOKS`·`dispatch_all`·`send_skill_request` 참조가 남아 있지 않다.
- **`docs/*.md` 를 수정하지 마라.** 문서 동기화는 제출 서류 작업에서 함께 처리하기로 확정됐다.

## Acceptance Criteria

전체 검증을 실행한다 (`docs/DEVELOPMENT.md` 「검증 기준」).

```bash
npm run lint
npm run test
npm --prefix web run build
.venv/bin/python -m pytest -q
```

죽은 참조가 남지 않았는지 확인한다.

```bash
grep -rn "AGENT_FIELD_SCOPES\|RELAYED_FIELDS\|RECEIPT_KEYS\|RESULT_TYPES\|PLAYBOOKS\|dispatch_all\|send_skill_request\|AUTH_REQUIRED" server/ ; echo "^ 위 grep 결과가 비어야 한다"
test ! -f server/orchestrator/routing.py && test ! -f server/orchestrator/claim.py && echo "삭제 확인"
```

## 검증 절차

1. 위 AC 커맨드를 전부 실행한다. **web 빌드와 web 테스트도 통과해야 한다** —
   이 task 는 web 소스를 건드리지 않았으므로 통과해야 정상이다.
   (실제 화면이 새 API 응답을 읽는 것은 다음 task 의 일이며, 이 step 의 AC 가 아니다.)
2. 아키텍처 체크리스트를 확인한다:
   - CLAUDE.md 비협상 규칙 하나하나에 대응하는 테스트가 있는가?
   - 웨이브 안이 동시 실행인가? (ADR-009·014)
   - 위임이 discovery 가 확정한 대상에만 나가는가? (브로드캐스트 금지)
   - 동의·위임장·최소화를 우회하는 경로가 없는가? (ADR-006)
   - 감사에 남지 않는 실패가 없는가? (ADR-005)
3. 결과에 따라 `phases/6-agent-network/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 테스트를 통과시키려고 프로덕션 코드의 안전장치를 완화하지 마라. 이유: 이 step 의 목적이 안전장치의 증명이다. 테스트가 막히면 테스트가 아니라 구현이 틀렸는지를 먼저 의심하라.
- 실패하는 테스트를 삭제하거나 `skip` 하지 마라. 이유: 앞선 step 의 결함을 여기서 덮으면 남은 시간에 발견할 기회가 없다. 고칠 수 없으면 `error` 로 남기고 사유를 적어라.
- 유료 LLM 호출을 기본 실행 경로에 넣지 마라. 이유: `conftest.py` 가 `live` 마커를 기본 실행에서 제외하는 이유와 같다.
- 새 기능을 추가하지 마라. 이유: 이 step 은 검증 step 이다. 빠진 기능을 발견하면 그 사실을 `summary` 에 적어라.
- `docs/*.md` 를 수정하지 마라. 이유: 문서 동기화는 제출 서류 작업에 합치기로 확정됐다.
- `web/**` 를 수정하지 마라. 이유: 화면 복구는 다음 task 다. 이 step 에서 web 을 고치기 시작하면 범위가 무너진다.
