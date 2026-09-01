# Step 3: claim

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`, `/docs/adr/README.md` — ADR-004, ADR-006, ADR-008, ADR-014
- `/docs/PROCESS.md` — 「A-2 별지 제1호서식 실제 기재 항목」 표, 「참고: 경찰 신고 단계」, 「미확인 항목」
- `/docs/PRD.md` — 심사자 여정 3~5번
- `server/orchestrator/minimize.py` — `AGENT_FIELD_SCOPES`. **payload 의 필드 경로는 이 표와 정확히 일치해야 한다**
- `server/orchestrator/profile.py` — `load_profile()` 이 주는 프로필 구조 (직전 step 들에서 `holder` 가 추가됐다)
- `server/orchestrator/diagnosis.py` — `_card()`·`_transaction()` 이 만드는 진단 카드 구조
- `server/orchestrator/routing.py` — `Selection`(`structured_only` 포함)
- `server/orchestrator/dispatch.py` — `dispatch_all(payloads=...)` 이 받는 형식, 중계로 채워지는 필드
- `server/agents/*/agent.py` — 각 에이전트가 실제로 요구하는 필드 (`REQUIRED_*`)
- `server/tests/test_dispatch.py` — 상단 `PAYLOADS` 상수. **이 step 이 그것을 실행 경로로 대체한다**

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 배경

`dispatch_all(payloads=...)` 은 에이전트별 base payload 를 받지만, 그것을 만드는 코드가 없다.
지금은 테스트 상수 `PAYLOADS` 만 있다. 이 step 에서 **저장된 프로필과 진단 카드로부터 각 기관의
서식 필드를 조립하는 모듈**을 만든다.

## 작업

### `server/orchestrator/claim.py` (신규)

```python
FRAUD_TYPES: dict[str, dict]   # 코드 → {label, statement} — 화면 선택지이자 진술 문장의 출처

def build_payloads(
    *, session_id: str, selections: list[Selection], fraud_type: str
) -> dict[str, dict]: ...
```

`build_payloads` 는 `load_profile(session_id)` 와 그 세션의 진단 Work(카드)를 읽어 **선별된 에이전트에
대해서만** payload 를 만든다. 선별되지 않은 에이전트의 payload 를 만들지 마라.

에이전트별 조립 규칙:

- **bank-a** (`file_relief_claim`) — 신원 4항목(이름·생년월일·연락처·주소) + `damage_detail` +
  `claim_reason` + `damage_transfer.occurred_at`·`damage_transfer.amount_krw`.
  `damage_transfer` 값은 **진단 카드의 `transaction`** 에서 그대로 온다(허브가 마이데이터로 아는 값이다).
- **fss-relief** (`draft_relief_application`) — `victim.*`, `transfer.*`(송금 계좌 — 프로필의 기관명·
  계좌번호·상품명·예금주), `refund_account.*`, `claim_reason`.
  **`fraud_account.*` 는 넣지 마라.** 허브는 사기계좌를 모른다(은행A 가 접수 응답으로 알려주는데, 두
  기관은 같은 웨이브에서 동시에 출발한다 — ADR-014). 별지 제1호서식 초안의 그 칸은 비어 있는 것이
  사실이다. 초안을 받는 사람이 채운다.
- **credit-guard** (`register_identity_theft_block`) — 이름·주민등록번호·휴대전화·유선전화 4항목.
  **전부 프로필의 원본 값이어야 한다.** 이 에이전트는 `structured_only` 다 — LLM 이 만든 문장이나
  가공된 값을 넣지 마라 (ADR-008, 지난 리뷰 지적 #2).
- **bank-b** (`suspend_fraud_account`) — `request_reason`, `victim.*`, `deposit.*`.
  **`target_account.*` 는 넣지 마라** — 은행A 응답에서 dispatch 가 중계한다.
  `officer.*`(송금은행 담당자)도 넣지 마라 — 허브가 모르는 값이다. 지어내면 데모가 사실을 위조한다.

자유 텍스트(`damage_detail`·`claim_reason`·`request_reason`)는 **코드가 조립한다. LLM 을 쓰지 마라.**
`FRAUD_TYPES` 의 정형 문장과 진단 카드의 값(시각·금액·기관)을 합쳐 만든다. 사기 유형은 사용자가
착수 동의 시 고르는 값이며(다음 step 에서 API 로 받는다), 알 수 없는 코드는 조용히 기본값으로
넘기지 말고 `ValueError` 로 거절하라.

금액·시각 표기는 기존 헬퍼(`diagnosis.format_krw` 등)를 재사용하라 — 같은 값이 화면과 신청서에서
다르게 보이면 안 된다.

### 경찰 사건접수번호는 payload 에 넣지 않는다

`docs/PROCESS.md` 를 읽으면 **별지 제1호서식에 경찰 사건접수번호 란은 없다**. 서식 상단의 「접수번호」는
수신 기관이 채우는 음영란이고, 사건사고사실확인원은 법정 필수 첨부가 아니다(필수는 신분증 사본).

따라서 경찰 접수번호는 **어떤 에이전트 payload 에도 넣지 마라**. 그것은 사용자 보드의 대응 항목으로만
존재한다(다음 step 들에서 Work 로 다룬다). `minimize.AGENT_FIELD_SCOPES` 에 관련 필드를 추가하지 마라 —
서식에 없는 항목을 만들면 이 데모가 절차를 위조하는 것이 된다.

### 테스트 (TDD — 먼저 작성한다)

새 파일 `server/tests/test_claim.py`:
- 조립된 payload 의 **모든 잎 경로가 `AGENT_FIELD_SCOPES` 의 해당 에이전트 범위 안에 있다** —
  이것을 각 에이전트에 대해 parametrize 로 증명하라. (범위 밖 필드는 `minimize` 가 자르지만, 자를 일이
  애초에 없어야 한다. 차단 로그가 정상 경로에서 쌓이면 감사 로그가 노이즈가 된다.)
- 각 에이전트의 `REQUIRED_*` 필드가 빠짐없이 들어 있다 (에이전트 모듈의 상수를 직접 참조해 증명하라 —
  목록을 테스트에 옮겨 적으면 에이전트가 바뀔 때 테스트가 거짓말을 한다)
- bank-b payload 에 `target_account` 와 `officer` 가 **없다**
- fss-relief payload 에 `fraud_account` 가 **없다**
- credit-guard payload 의 값이 프로필 원본과 **문자 그대로 같다**
- 어떤 payload 에도 경찰 접수번호가 없다
- 선별되지 않은 에이전트의 payload 는 만들어지지 않는다
- 알 수 없는 `fraud_type` 은 `ValueError`
- 프로필이 없으면 조립하지 않고 실패한다 (빈 값으로 신청서를 만들지 않는다)

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 `build_payloads` 시그니처와 `FRAUD_TYPES` 코드 목록을 담아라 — 다음 step 의 동의 API 가
그 코드를 화면 선택지로 쓴다.

## 금지사항

- 자유 텍스트를 LLM 으로 만들지 마라. 이유: 신청서 진술은 사용자가 고른 유형과 진단된 사실에서만
  나와야 한다. LLM 이 피해 사실을 서술하면 허브가 사실을 지어내는 것이다.
- 허브가 모르는 값(사기계좌, 송금은행 담당자, 지점명 등)을 그럴듯한 값으로 채우지 마라. 이유: 데모가
  절차를 위조하게 된다. 모르면 비워라.
- `minimize.AGENT_FIELD_SCOPES` 를 늘려 payload 를 통과시키지 마라. 이유: 범위표는 서식에서 파생된
  것이고, 코드 편의로 넓히면 최소화 원칙이 무너진다. 범위에 없는 값이 필요하면 그 값이 정말 필요한지
  부터 의심하라.
- `server/tests/test_dispatch.py` 의 기존 시나리오를 깨뜨리지 마라. 이유: 그 파일이 task 1 의 핵심
  증명이다. `PAYLOADS` 상수를 `claim.build_payloads` 로 바꾸는 것은 다음 step(통합) 소관이며, 이
  step 에서는 새 모듈과 그 테스트만 추가한다.
- 기존 테스트를 깨뜨리지 마라.
