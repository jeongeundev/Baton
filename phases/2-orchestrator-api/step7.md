# Step 7: company-api

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — 「데이터 흐름」의 `[기업-등록]`·`[기업-수신]`·`[환류]`
- `/docs/adr/README.md` — **ADR-011**(3역할 루프), **ADR-013**(등록 검증), ADR-008(심사자가 등록하는 에이전트)
- `/docs/PRD.md` — 「MVP 정의」, 심사자 여정 1·7번, 「핵심 기능」 6
- `server/orchestrator/registry.py` — `register_agent`·`list_agents`·`get_agent`·`seed_registry`·`ALLOWED_AGENT_PATHS`
- `server/orchestrator/db.py` — `agents` 테이블
- `server/orchestrator/routing.py` — `select_agents` 가 `registry.get_agent` 를 부르는 자리
- `server/orchestrator/dispatch.py` — `RECEIPT_KEYS`(금감원이 없는 이유가 주석에 있다), FILED 전이 지점
- `server/orchestrator/work.py`, `audit.py`, `main.py`
- `server/tests/test_registry.py`, `server/tests/test_routing.py`, `server/tests/test_dispatch.py`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

### 1. 레지스트리를 세션 소유로 (seed 는 전역)

지금 `agents` 테이블은 전역이다. 심사위원이 여러 명이면 두 번째 사람부터는 credit-guard 가 이미
등록된 상태를 보게 되어, ADR-008 이 노린 "등록의 효과가 눈에 보인다"가 사라진다.

- `agents` 테이블에 소유 세션 컬럼을 추가한다. **seed 3종(bank-a·bank-b·fss-relief)은 NULL = 전역**,
  심사자가 등록한 것은 그 세션 소유다
- `list_agents`·`get_agent` 는 세션을 받아 **전역 + 그 세션 소유**를 돌려준다. 세션 인자가 없을 때의
  동작을 명확히 정하고 주석에 적어라
- `register_agent` 는 등록을 요청한 세션의 소유로 넣는다. 중복 검사도 같은 범위 안에서 한다 —
  다른 세션이 등록했다는 이유로 거부하면 심사자가 등록을 못 한다
- `routing.select_agents` 가 세션을 넘기도록 고친다. **이 경로가 빠지면 심사자가 등록한 에이전트가
  라우팅에 잡히지 않는다** — 등록 → 대응 항목 증가라는 루프가 끊긴다

기존 검증 로직(화이트리스트·카드 해석·`url_mismatch`·7단계 사유 코드)은 **그대로 둔다**. 이 step 의
변경은 소유 범위뿐이다.

### 2. 기업 API

- **등록**: Agent Card URL 을 받아 `register_agent` 로 검증·등록. 거부되면 **사유 코드와 사유 문구를
  그대로** 응답한다 — 미인증 URL 이 왜 거부됐는지 화면에 보이는 것이 ADR-013 의 증명이다.
  거부를 4xx 로 내보내되 오류 형식이 아니라 결과로 다루어라(감사에는 이미 기록된다)
- **목록**: 등록된 에이전트와 각자의 스킬. 전역/세션 소유를 구분해 보여줄 수 있게 표시하라
- **요청함**: 그 기관에 도착한 위임 목록. 각 항목에 담을 것 —
  Work 상태·시각·경과·접수번호·**전달된 필드 경로 목록**(`DELEGATION_STARTED` 이벤트의 `fields`).
  **값은 담지 마라.** 허브는 보낸 값을 보관하지 않는다(그 값은 에이전트가 갖는다). 요청함이 증명하는
  것은 "동의 범위 밖은 애초에 가지 않았다"이고, 그것은 필드 경로 목록으로 드러난다
- **접수 확인**: Work 를 `FILED` → `CONFIRMED` 로 넘긴다. 이미 확인된 것·접수되지 않은 것에 대한
  요청은 `InvalidTransition` 을 4xx 로 변환해 거절한다 (`work.transition` 의 표를 우회하지 마라)
- **현황 숫자**: 그 기관이 흡수한 요청 건수·상태별 집계 (PRD 핵심 기능 6)

**범위**: 요청함·현황은 **그 세션의 Work** 를 본다. 심사자 한 사람이 두 역할을 오가며 루프를 닫는
것이 MVP 정의이고(ADR-011), 세션을 넘나들면 다른 심사자의 진행이 섞여 보인다.

### 3. 금감원 Work 의 종착 표시 (지난 리뷰 L6)

`RECEIPT_KEYS` 에 fss-relief 가 없는 것에서 보듯, 금감원은 **접수하지 않는다** — 초안과 시한을 준다
(법 제3조제1항 vs 제5·9·10조). 그런데 위임 Work 는 `FILED`("접수됨") 로 끝나 화면이 사실과 달라진다.

위임 Work 가 성공으로 닫힐 때 `detail` 에 **결과 종류**를 남겨라(예: 접수 / 초안 수령). 상태 기계
(`WorkStatus`·`ALLOWED_TRANSITIONS`)는 바꾸지 말고, 표시용 라벨을 서버가 이 값으로 정해 함께 내려라.
접수번호를 받은 위임과 받지 않은 위임은 화면에서 다르게 읽혀야 한다.

### 4. 테스트 (TDD — 먼저 작성한다)

`server/tests/test_company_api.py`(신규) + 기존 `test_registry.py`·`test_routing.py` 보강:

- 심사자가 등록한 에이전트는 **그 세션에서만** 보이고, 다른 세션에는 보이지 않는다
- seed 3종은 모든 세션에서 보인다
- 등록 후 라우팅 선별 결과에 그 에이전트가 **추가된다** (등록 전에는 `not_registered` 로 제외됐다)
- 미인증 URL 은 사유 코드와 함께 거부되고 감사에 남는다 (기존 7단계 사유 코드가 그대로 동작하는지
  회귀 확인)
- 요청함 항목에 전달된 **필드 경로**가 있고 **값은 없다** (주민등록번호·이름·주소 문자열이 응답
  어디에도 없음을 증명하라)
- 접수 확인이 사용자 보드의 Work 상태를 바꾼다 (같은 Work 를 사용자 API 로 조회해 증명하라 — 두
  화면이 같은 스트림의 두 관점이라는 ADR-011 의 증명이다)
- 접수되지 않은 Work 에 대한 접수 확인은 거절된다
- 금감원 위임 Work 의 결과 종류가 접수와 구분된다

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? (특히 "사용자 보드와 기업 요청함은 같은 Work·audit
     스트림의 두 관점 — 별도 데이터 모델 금지")
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 기업 엔드포인트 경로 목록, 레지스트리 소유 컬럼 이름과 seed 규칙, 결과 종류 필드
이름을 담아라.

## 금지사항

- 요청함용 별도 테이블·모델을 만들지 마라. 이유: CLAUDE.md CRITICAL — 사용자 보드와 기업 요청함은
  같은 Work·audit 스트림의 두 관점이다.
- 요청함에 전달된 **값**을 담기 위해 payload 를 저장하지 마라. 이유: 허브는 최소만 보관한다. 값을
  보관하는 순간 "허브는 최소만 갖는다"는 주장이 거짓이 된다.
- 등록 검증 로직(화이트리스트·카드 해석·URL 대조)을 완화하거나 건너뛰는 경로를 만들지 마라. 이유:
  ADR-013 의 증명이 무너진다. 심사자가 아무 URL 이나 넣어보는 것이 시연의 일부다.
- `work.transition` 의 상태 표를 우회해 상태를 직접 UPDATE 하지 마라. 이유: 전이 표가 보드의 사실성을
  지키는 유일한 장치다.
- seed 3종을 세션 소유로 바꾸지 마라. 이유: 매 세션 등록을 다시 해야 하고, 심사자 여정 2번(바로
  검진 시작)이 깨진다.
- 기존 테스트를 깨뜨리지 마라.
