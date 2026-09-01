# Step 3: agent-credit-guard

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/PROCESS.md` — 명의도용 차단 등록의 현실 절차. 이 에이전트의 스킬과 응답 필드가 여기서 파생된다. **없으면 아래 "선행 조건 확인"에 따라 blocked 처리하라.**
- `/docs/adr/README.md` — **ADR-008(이기종 에이전트 혼합)**, ADR-013(등록 검증)
- `/docs/PRD.md` — 에이전트 구성 표의 명의보호 항목, 심사자 여정 1·3
- `/docs/ARCHITECTURE.md` — credit-guard는 "서버에는 떠 있으나 레지스트리 미등록 상태로 시작 → 심사자가 등록"
- `/CLAUDE.md` — CRITICAL 규칙, "credit-guard는 규칙 기반 — 정형 질의만 보낸다 (ADR-008)"
- `/server/agents/common/` 전체 — step 1의 골격
- `/server/agents/bank_a/agent.py` — step 2에서 만든 LLM 에이전트의 구조 (같은 골격을 쓰되 LLM만 빠진다)

step 1·2에서 만들어진 코드를 꼼꼼히 읽고, 골격을 그대로 따르는지 확인하며 작업하라.

## 배경: 이 에이전트가 규칙 기반인 이유

ADR-008의 증명 대상은 두 가지다. (1) 현실의 기관 에이전트는 수준이 제각각이어도 허브가 흡수한다. (2) **심사자가 직접 등록하는 에이전트가 규칙 기반이므로, "단순한 에이전트도 표준만 지키면 붙는다"가 등록 행위 자체로 증명된다.**

따라서 이 에이전트는 **LLM을 전혀 쓰지 않으면서도 step 1의 동일한 골격과 동일한 A2A 표면**을 가져야 한다. 골격이 같다는 점이 증명의 핵심이다.

## 선행 조건 확인 (작업 시작 전 반드시 수행)

`docs/PROCESS.md`가 없으면 **어떤 파일도 만들지 말고** step 3을 `blocked` + `blocked_reason: "docs/PROCESS.md 부재 — 명의도용 차단 등록 절차와 응답 필드가 이 검증표에서 파생됨"`으로 기록하고 즉시 중단하라.

## 작업

```
server/agents/credit_guard/__init__.py     # create_app() 노출
server/agents/credit_guard/agent.py        # 카드·스킬 선언 + BatonAgentExecutor 하위 클래스
server/agents/credit_guard/data/*.json     # 절차·템플릿 데이터 (합성)
```

스킬: 명의도용 차단 등록. 스킬 id와 payload 필드, 응답 `data` 필드는 `docs/PROCESS.md`에서 도출하라.

**기관 표시명(확정)** — Agent Card의 `name`·`description`이 가리키는 기관은 **데모용 통합 창구**다. 금감원 개인정보 노출자 사고예방시스템(pd.fss.or.kr)과 KAIT 명의도용방지서비스(msafer.or.kr), 두 실재 창구를 하나로 묶은 가상 기관이며 `description`에 그 사실을 밝혀라. **기관명으로 `신용정보원`을 쓰지 마라. 이유: 두 제도 모두 신용정보원 소관이 아니다 — PRD의 "명의보호 (신용정보원)"은 사실 오류이며 `docs/PROCESS.md` 「PRD와의 차이」 #4에 정정돼 있다.** payload 필드는 1차 자료로 확인된 노출자 등록 4항목(성명·주민등록번호·휴대폰번호·전화번호, PROCESS.md D-2)을 근거로 삼아라. 등록 **유효기간은 미확인 항목**이므로(PROCESS.md #20) 만료일을 지어내지 마라.

**반드시 지켜야 할 규칙:**

1. **LLM을 import조차 하지 마라.** `server/agents/common/llm.py`를 참조하지 않는다. 이 에이전트는 규칙 기반임이 코드로 드러나야 한다 (ADR-008).
2. **정형 질의 검증**: payload가 요구 필드를 갖추지 못했거나 형식을 벗어나면, 추측해서 처리하지 말고 `failed` 응답으로 **어떤 필드가 왜 부족한지** 돌려줘라. 이유: ADR-008의 트레이드오프 — "credit-guard는 자유 질문 대응력이 낮음. 라우팅이 정형 질의만 보내도록 설계". 에이전트 측에서도 정형성을 강제해야 그 설계가 실제로 성립한다.
3. 등록번호 생성은 코드가 한다 (step 2와 동일 원칙).
4. Agent Card는 다른 에이전트와 **동일한 방식**으로 `build_agent_card()`로 만든다. 규칙 기반이라고 카드 형식을 달리하지 마라 — 그러면 "표준만 지키면 붙는다"가 성립하지 않는다.

### 레지스트리 미등록 상태

이 에이전트는 서버에 떠 있지만 레지스트리에는 등록되지 않은 상태로 시작한다. **레지스트리는 task 1 소관이므로 이 step에서는 레지스트리 관련 코드를 만들지 마라.** 다만 카드가 유효해야 심사자가 등록할 수 있으므로, 카드 유효성 테스트를 확실히 하라.

### 테스트

- `server/tests/test_credit_guard.py` — 정형 질의 성공 / 필드 누락 시 `failed`와 사유 / 등록번호 형식 / **`anthropic` 모듈에 의존하지 않음**을 확인
- `server/tests/test_agent.py`(step 2에서 생성) — 공통 계약 테스트의 parametrize 목록에 credit_guard를 **추가**하라. 이 에이전트가 다른 셋과 동일한 계약을 만족한다는 것이 ADR-008의 증명이다

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q                 # 전체 통과
env -u ANTHROPIC_API_KEY .venv/bin/python -m pytest -q   # 키 없이도 전체 통과
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - `credit_guard`가 `anthropic`을 전혀 참조하지 않는가 (ADR-008)?
   - step 1의 골격(`build_agent_card`, `BatonAgentExecutor`, `create_agent_app`)을 다른 에이전트와 동일하게 쓰는가?
   - 공통 계약 테스트에 credit_guard가 포함되어 통과하는가?
   - mock 데이터가 `server/agents/credit_guard/` 안에만 있는가 (ADR-004)?
3. 결과에 따라 `phases/0-foundation/index.json`의 step 3을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"` (스킬 id와 요구 payload 필드를 요약에 포함하라)
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `anthropic`을 import하지 마라. 이유: 규칙 기반임이 코드로 증명되어야 한다 (ADR-008).
- 부족한 payload를 추측해 처리하지 마라. 명시적으로 `failed`와 사유를 반환하라.
- 레지스트리 등록·검증 코드를 만들지 마라. 이유: task 1(`1-orchestrator`)의 registry step 소관이다.
- 이 에이전트만 다른 카드 형식이나 다른 응답 봉투를 쓰지 마라. 이유: 동일 표준을 지킨다는 점이 이 에이전트의 존재 이유다.
- 기존 테스트를 깨뜨리지 마라.
