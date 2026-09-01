# Step 2: agents-llm

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/PROCESS.md` — **사기 대응 현실 절차 검증표**. 이 step에서 만드는 스킬 정의·응답 필드·시한 일수가 전부 이 표에서 파생된다. **이 파일이 없으면 아래 "선행 조건 확인"에 따라 즉시 blocked 처리하라.**
- `/docs/PRD.md` — 에이전트 구성 표(각 에이전트의 보유 mock 데이터와 스킬), 심사자 여정 3~5
- `/docs/ARCHITECTURE.md` — 디렉토리 구조, 데이터 이원화 원칙
- `/docs/adr/README.md` — ADR-003(LLM은 `claude-opus-5`), ADR-004(데이터 이원화), ADR-008(이기종 에이전트)
- `/CLAUDE.md` — CRITICAL 규칙
- `/server/agents/common/card.py`, `/server/agents/common/executor.py`, `/server/agents/common/app.py` — step 1의 에이전트 골격
- `/server/tests/` — step 1의 테스트 관례

step 1에서 만들어진 골격 코드를 꼼꼼히 읽고, `BatonAgentExecutor.handle()`의 시그니처와 응답 봉투 형식을 정확히 파악한 뒤 작업하라.

## 선행 조건 확인 (작업 시작 전 반드시 수행)

`docs/PROCESS.md`가 존재하는지 먼저 확인하라. 없다면 **어떤 파일도 만들지 말고** 즉시 `phases/0-foundation/index.json`의 step 2를 다음과 같이 기록하고 중단하라:

```json
{ "step": 2, "name": "agents-llm", "status": "blocked",
  "blocked_reason": "docs/PROCESS.md 부재 — 에이전트 스킬 정의·mock 응답 필드·법정 시한이 이 검증표에서 파생되므로 선행 작성이 필요함" }
```

이유: PRD의 절차 서술("지급정지 후 3영업일" 등)은 미검증 리서치 요약이다. 검증되지 않은 절차로 mock 응답과 시한을 굳히면 이후 모든 step과 심사 산출물이 그 오류를 물려받는다.

## 작업

LLM 기반 에이전트 3종을 만든다. 셋 다 step 1의 `BatonAgentExecutor`를 상속하며, 골격을 벗어난 자체 서버 코드를 만들지 않는다.

| 디렉토리 | 기관 | 보유 mock 데이터 (합성) | 스킬 |
|---|---|---|---|
| `server/agents/bank_a/` | 주거래·송금 은행 | 고객 계좌·최근 이체 내역 | 이상거래 확인, 지급정지 접수 |
| `server/agents/bank_b/` | 입금(사기계좌) 은행 | 사기 의심 계좌 정보 | 사기계좌 지급정지 접수 |
| `server/agents/fss_relief/` | 금감원 피해구제 | 피해구제 절차·서식 규정 | 피해구제 신청 초안 작성, 시한 안내 |

스킬 id, 각 스킬의 입력 payload 필드, 응답 `data` 필드는 **`docs/PROCESS.md`의 절차 표에서 도출하라**. PRD의 서술과 PROCESS.md가 다르면 **PROCESS.md를 따르고**, 차이를 step summary에 적어라.

### 1. `server/agents/common/llm.py` — LLM 헬퍼

```python
def get_client() -> "anthropic.AsyncAnthropic": ...
async def ask_structured(*, system: str, user: str, schema: dict) -> dict: ...
```

**반드시 지켜야 할 규칙:**

- **lazy 초기화**: 모듈 import 시점에 클라이언트를 만들지 마라. `ANTHROPIC_API_KEY`가 없어도 `import`와 **서버 기동이 성공해야 한다**. 키가 없는 상태에서 실제 호출이 일어날 때만 명확한 에러를 반환하라. 이유: step 5의 통합 테스트와 CI가 API 키 없이 돌아야 하고, 키 부재로 서버가 죽으면 이후 step이 전부 blocked된다.
- 모델은 `claude-opus-5`를 쓴다 (ADR-003, CLAUDE.md). 다른 모델로 바꾸지 마라.
- anthropic SDK는 1.x다. 호출 파라미터(structured outputs `output_config.format`, thinking, effort 등)는 **설치본과 SDK 문서에서 확인하라** — 기억에 의존해 추측하지 마라.
- LLM 응답을 그대로 A2A 응답으로 흘리지 마라. 정해진 필드만 뽑아 구조화된 `data`로 조립하라. 이유: CLAUDE.md CRITICAL — 에이전트 응답이 오케스트레이터의 행동을 지시하게 두어서는 안 된다.

### 2. 각 에이전트 디렉토리 구조

```
server/agents/<agent>/__init__.py     # create_app() 노출
server/agents/<agent>/agent.py        # 카드·스킬 선언 + BatonAgentExecutor 하위 클래스
server/agents/<agent>/data/*.json     # 합성 mock 데이터
```

mock 데이터는 **`.json` 파일**로 두고 `agent.py`에서 로드하라. 파이썬 모듈로 만들지 마라 — 데이터와 로직의 경계가 흐려지고, orchestrator가 import할 수 있는 표면이 생긴다.

### 3. 접수번호는 코드가 만든다

지급정지·피해구제 접수번호처럼 **이후 감사·환류의 키가 되는 식별자는 LLM이 생성하게 하지 마라.** 기관 접두어 + 결정론적 규칙으로 코드에서 만들어라 (예: `BANKA-YYYYMMDD-NNNN`). 이유: LLM이 만든 번호는 재현되지 않아 Work 상태 환류(기업 [접수 확인] → 사용자 Work 갱신)의 대조 키로 쓸 수 없다.

### 4. 테스트

- `server/tests/test_llm.py` — lazy 초기화 검증: **API 키가 없는 환경에서도 import와 앱 생성이 성공**하고, 실제 호출 시에만 명확한 에러가 나는지
- `server/tests/test_agent.py` — **세 에이전트 공통 계약 테스트**. parametrize로 셋 모두에 대해: 카드가 노출되고, 선언한 스킬만 실행되며, 미선언 스킬은 `failed`이고, 응답이 고정된 구조화 봉투인지 확인
- `server/tests/test_bank_a.py` / `test_bank_b.py` / `test_fss_relief.py` — 에이전트별 스킬 동작. **LLM 호출은 전부 mock하라.** 실제 API를 호출하는 테스트를 만들지 마라 (비용·네트워크 의존·비결정성)

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q     # 전체 통과 (ANTHROPIC_API_KEY 없이도)
```

키가 설정된 환경이라면 아래로 키 없는 상황도 검증하라:

```bash
env -u ANTHROPIC_API_KEY .venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - mock 데이터가 각 에이전트 디렉토리 **안에만** 있는가? `server/orchestrator/`나 `web/`에서 읽는 코드가 없는가 (ADR-004, CLAUDE.md CRITICAL)?
   - 세 에이전트가 전부 `server/agents/common/`의 골격에서 파생되었는가 (ARCHITECTURE)?
   - 모델이 `claude-opus-5`인가 (ADR-003)?
   - 스킬 정의와 시한이 `docs/PROCESS.md`에서 도출되었는가?
3. 결과에 따라 `phases/0-foundation/index.json`의 step 2를 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"` (다음 step이 쓸 수 있도록 **각 에이전트의 스킬 id 목록**을 요약에 포함하라)
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `docs/PROCESS.md` 없이 절차·시한을 추측해 진행하지 마라. blocked 처리하고 중단하라. 이유: 검증되지 않은 절차가 mock 응답·시한 Work·심사 산출물에 그대로 굳는다.
- 모듈 import 시점에 anthropic 클라이언트를 만들지 마라. 이유: API 키가 없는 환경에서 서버 기동과 이후 모든 step이 blocked된다.
- 테스트에서 실제 Anthropic API를 호출하지 마라. 전부 mock하라.
- 접수번호·사건번호 같은 식별자를 LLM이 생성하게 하지 마라. 이유: 재현되지 않아 Work 환류의 대조 키로 쓸 수 없다.
- `credit_guard`를 만들지 마라. 이유: step 3 소관이며 LLM 없는 규칙 기반이라 설계가 다르다.
- mock 데이터를 `server/agents/common/`이나 `server/orchestrator/`에 두지 마라 (ADR-004).
- 에이전트에 A2A 외의 자체 REST 엔드포인트를 추가하지 마라 (ADR-001).
- 기존 테스트를 깨뜨리지 마라.
