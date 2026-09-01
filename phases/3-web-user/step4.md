# Step 4: consent-mandate

이 task(`3-web-user`)는 Baton 의 **사용자 공간 프론트엔드**를 만든다. 이 step 은 좌측 대응 스트림의
핵심 — **승인 ①(착수 동의)과 승인 ②(위임장)** — 을 만들고, 위임장 승인이 병렬 위임을 실제로
출발시키게 한다. PRD 심사자 여정 3·5 번이다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `docs/adr/README.md` — **ADR-006(동의·위임장은 결정론적 코드로 강제)**, ADR-009, ADR-013, ADR-014
- `docs/PRD.md` — 심사자 여정 3·4·5, 핵심기능 3(승인 2회 원칙), 보안 4계층
- `docs/ARCHITECTURE.md`, `docs/UI_GUIDE.md`
- `web/src/lib/api.ts`, `web/src/types/api.ts` — step 0
- `web/src/components/SessionWorkspace.tsx` — step 2 의 좌측 대응 스트림. 여기에 카드를 얹는다
- `web/src/components/ActivityPanel.tsx`, `web/src/lib/useEvents.ts` — step 3
- `server/orchestrator/main.py` — `get_consent_card`, `grant_user_consent`, `issue_user_mandate`,
  `start_dispatch` 와 각 실패 코드
- `server/orchestrator/routing.py` — `skipped` 의 `code`(`not_registered`, `skill_not_declared`)
- `server/orchestrator/consent.py` 의 `build_consent_scope`, `server/orchestrator/minimize.py` —
  화면에 적힌 필드와 실제로 나가는 필드가 같은 데이터에서 온다는 사실
- `server/orchestrator/claim.py` 의 `FRAUD_TYPES`
- `server/tests/test_user_api.py`, `server/tests/test_flow_api.py`, `server/tests/test_journey.py`

## 작업

### 1. `web/src/components/ConsentCard.tsx` — 승인 ①

`getConsentCard(sessionId)` 로 받은 것을 표시한다:

- **선별된 기관** — 기관명, 스킬, **선별 이유(`reason`)**, `depends_on` 이 있으면 "은행A 접수 후 이어 출발"
- **제외된 기관과 사유** — `skipped[]` 의 `reason` 을 그대로. **이것을 숨기지 마라.**
  이유: 명의보호(credit-guard)가 `not_registered` 로 빠져 있다가 심사자가 기업 모드에서 등록하면
  선별 목록에 나타난다 — 등록의 효과가 눈에 보이는 것이 ADR-008·PRD 여정 1의 증명이다.
- **각 기관에 나갈 필드** — `scope.fields[agent_id]` 를 그대로 나열한다.
  **필드 목록을 web 에서 만들거나 다듬지 마라.** 이유: 카드에 적힌 것과 실제로 나가는 것이
  같은 데이터(`minimize.AGENT_FIELD_SCOPES`)에서 와야 동의가 형식으로 남지 않는다.
- **사기 유형 선택** — `fraud_types` 를 라디오로. 선택 전에는 승인 버튼 비활성.
  각 항목의 `statement` 를 함께 보여준다(신청서에 들어갈 문장이다).
- `[동의하고 대응 시작]` → `grantConsent(sessionId, fraudType)`

동의가 이미 있는 세션에서는 카드를 승인된 모습으로 보여주고 `[동의 철회]`(`revokeConsent`)를 둔다.
철회는 Reversal 증명이다 — 숨기지 마라.

### 2. `web/src/components/MandateCard.tsx` — 승인 ②

동의가 승인된 뒤에 나타난다. 표시할 것:

- 위임 범위: `grants`(기관 → 허용된 행위 목록)를 사람이 읽는 문장으로
- 만료: `expires_at` — 남은 시간과 함께
- 철회 가능하다는 사실과 `[위임장 철회]`(`revokeMandate`)
- "위임장 없이는 어떤 신청도 나가지 않는다"는 한 줄 (ADR-006)

`[위임장 승인하고 신청 제출]` 을 누르면 **`issueMandate()` 성공 직후 `startDispatch()` 를 이어서 호출한다.**
버튼을 하나 더 만들지 마라 — PRD 의 승인 2회 원칙이 깨진다.

실패 처리:
- `startDispatch()` 가 409 `execution_already_started` → 에러가 아니라 "이미 실행 중" 안내로 처리하고
  화면을 실행 중 상태로 둔다. 이유: 새로고침 후 다시 눌렀거나 중복 클릭한 경우다
- 404 `not_found`(위임장 없음), 409 `no_consent` → `ApiError.reason` 을 그대로 보여준다
- 429(LLM 한도) → 잔여 호출이 없다는 안내

### 3. `SessionWorkspace` 에 스트림 단계 배선

좌측 스트림은 위에서 아래로 쌓인다: 진단 카드 → 동의 카드 → 위임장 카드 → (완료·대응 플랜은 step 6).

**새로고침 후 어디까지 진행됐는지는 서버 응답으로 추론한다** (별도 상태 API 를 만들지 마라):

- `getInbox()` 에 `type: "consent"` 항목이 있으면 → 아직 동의 전
- `type: "mandate"` 항목이 있으면 → 동의는 됐고 위임장 전
- `listWorks()` 에 `kind: "delegation"` Work 가 하나라도 있으면 → 위임이 이미 출발했다.
  이때는 위임장 승인 버튼을 다시 보여주지 마라
- 위임 Work 가 전부 `in_progress` 가 아니면 → 실행이 끝난 상태

실행 중에는 우측 활동 패널이 이미 실시간으로 채워진다. 좌측에서 같은 내용을 중복해 그리지 마라.

### 4. 테스트 (먼저 작성한다)

`web/src/components/ConsentCard.test.tsx`, `web/src/components/MandateCard.test.tsx`:

- `vi.mock("@/lib/api")` 로 대역화한다
- 최소 다음을 덮어라:
  1. 선별된 기관의 `reason` 과 **제외된 기관의 `reason`** 이 모두 화면에 보인다
  2. `scope.fields` 에 있는 필드 이름이 그대로 표시된다
  3. 사기 유형 선택 전에는 승인 버튼이 비활성이고, 선택 후 클릭하면
     `grantConsent(sessionId, "prosecutor_impersonation")` 이 호출된다
  4. 위임장 승인 시 `issueMandate` → `startDispatch` 순으로 호출된다
  5. `startDispatch` 가 409 `execution_already_started` 로 실패해도 에러 화면이 되지 않고
     실행 중 상태로 남는다
  6. `[동의 철회]`·`[위임장 철회]` 가 각각 `revokeConsent`·`revokeMandate` 를 호출한다

## Acceptance Criteria

```bash
cd web && npm run lint && npm run build && npm test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 컴포넌트는 `web/src/components/` 인가? 상태 라이브러리를 추가하지 않았는가?
   - ADR-006 — 동의·위임장의 판단은 전부 서버에 있고, web 은 서버 응답을 그리기만 하는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/3-web-user/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- **동의·위임장 검증을 web 에서 흉내 내지 마라.** 만료 여부·범위 검사·철회 판정을 프론트에서 계산해
  버튼을 열거나 잠그는 로직을 만들지 마라. 이유: ADR-006 — 안전장치는 서버 코드가 강제하고 테스트로
  증명된다. 프론트에 같은 판단을 두면 둘이 어긋나는 순간 "코드로 강제"라는 주장이 무너진다.
  화면은 서버가 준 값(`expires_at`, `revoked_at`, 에러 `code`)을 표시만 한다.
- **선별 대상을 web 에서 고르거나 순서를 바꾸지 마라.** 브로드캐스트 금지·선별 이유 기록은 서버 몫이다.
- **`skipped`(제외된 기관)를 화면에서 감추지 마라.**
- **필드 목록·기관 목록을 web 에 하드코딩하지 마라** (기관 표시명 매핑은 step 3 의 `agentName` 하나로 족하다).
- **위임장 승인 외에 별도의 "실행" 버튼을 만들지 마라** — 승인 2회 원칙.
- **`server/agents/*`·`server/mydata/*` 의 데이터를 읽지 마라** (ADR-004).
- Work 보드·인박스·완료 화면을 만들지 마라 — step 5·6 의 몫이다.
- 기존 테스트를 깨뜨리지 마라.
