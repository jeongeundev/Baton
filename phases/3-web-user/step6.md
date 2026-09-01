# Step 6: completion-brain

이 task(`3-web-user`)의 마지막 step 이다. **완료 화면**(과정 단축 대비)과 **대응 플랜**, 그리고 허브에
묻는 **질문 입력**을 만들어 사용자 여정을 닫는다. PRD 심사자 여정 6번이다.

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `docs/PRD.md` — **심사자 여정 6번의 대비 문구**와 핵심기능 5·7
- `docs/adr/README.md` — ADR-003(brain 은 읽기·종합 전용 tool runner), ADR-004
- `docs/PROCESS.md` — 「시한 통합표」와 467행 부근의 **대응 플랜 문구 교정 항목**
  ("신청서류(신분증 사본 포함) 제출 — 은행이 요청하면 사건사고사실확인원 추가")
- `docs/ARCHITECTURE.md`, `docs/UI_GUIDE.md`
- `web/src/lib/api.ts`, `web/src/types/api.ts` — step 0 (`getResponsePlan`, `askBrain`)
- `web/src/components/SessionWorkspace.tsx`, `WorkBoard.tsx`, `Inbox.tsx` — step 2·4·5 산출물
- `server/orchestrator/brain.py` — 무엇을 읽어 무엇을 만드는지, `BrainUnavailable` 이 언제 나는지
- `server/orchestrator/main.py` — `answer_brain_question`, `get_brain_response_plan`
- `server/orchestrator/session.py` — `LLM_CALL_LIMIT` 과 호출 소진 시 429
- `server/tests/test_brain.py`

## 작업

### 1. `web/src/components/CompletionSummary.tsx`

위임 실행이 끝났을 때(모든 `delegation` Work 가 `in_progress` 가 아닐 때) 좌측 스트림 마지막에 나타난다.

- **과정 단축 대비** — PRD 여정 6의 문구를 쓴다: 기존에는 4개 기관에 각각 전화·방문해 수 시간~수일이
  걸리고 시한을 놓치면 환급이 불가능했지만, 허브에서는 진단 후 승인 2번으로 수 분 내 전 기관 접수.
  **경과 시간 같은 수치를 지어내지 마라** — 표시할 수치는 서버가 준 것(각 위임의 `elapsed_ms`,
  접수된 기관 수, 접수번호 개수)에서만 만든다.
- 접수된 기관과 접수번호 목록(Work 에서 온다)
- 남은 것: 시한 Work(3영업일 서면 서류 제출)를 다시 강조

### 2. `web/src/components/ResponsePlan.tsx`

`getResponsePlan(sessionId)` 로 brain 이 종합한 대응 플랜(완료 항목 / 남은 항목)을 보여준다.

- 응답은 **문자열 하나**다. 줄 단위로 나눠 읽기 좋게 렌더하되, **마크다운/HTML 로 해석하지 마라**
  (`dangerouslySetInnerHTML` 금지).
- **자동으로 부르지 마라.** `[대응 플랜 보기]` 버튼으로 사용자가 눌렀을 때만 호출한다.
  이유: 세션당 LLM 호출이 8회로 제한돼 있다(`LLM_CALL_LIMIT`). 화면 진입마다 자동 호출하면
  심사자가 질문할 예산이 사라진다.
- 호출 후 `llm_calls_remaining` 을 화면에 갱신해 보여준다.

### 3. `web/src/components/AskBrain.tsx`

좌측 스트림 하단의 질문 입력창. `askBrain(sessionId, question)` → `answer` 를 문답 목록에 쌓는다.

- 빈 질문은 보내지 않는다 (서버도 400 `empty_question` 을 준다)
- 응답 대기 중 입력·버튼 비활성 (중복 호출로 예산이 두 번 깎이지 않게)
- **`answer` 는 데이터로만 렌더한다** — 텍스트 그대로. 응답 내용이 화면의 다음 행동을 결정하게 하지 마라
  (버튼을 만들거나, 다른 API 를 부르거나, 링크로 만들지 마라). 이유: CLAUDE.md CRITICAL —
  에이전트·LLM 응답은 명령이 아닌 데이터다.
- 이 허브의 brain 은 **읽기·종합 전용**이라는 사실을 한 줄로 안내한다: 질문으로는 아무것도 실행되지
  않는다. 실행은 승인 2회를 지난 위임뿐이다 (ADR-003).

에러 처리:
- **503 `brain_unavailable`** → "API 키가 없어 질문 기능만 꺼져 있다"는 안내를 보여주고
  **나머지 화면은 정상 동작해야 한다.** 이유: 서버가 그렇게 설계돼 있다 — brain 경로만 503 이고
  진단·위임·보드는 키 없이도 전부 돈다. 심사 환경에서 키가 빠져도 여정이 끊기면 안 된다.
- 429 → LLM 호출 한도 소진 안내. 남은 호출이 0 이면 입력창을 비활성으로 둔다.

### 4. 배선과 마무리

- `SessionWorkspace` 좌측 스트림 순서: 진단 → 동의 → 위임장 → 완료 요약 → 대응 플랜 → 질문 입력
- 세션 헤더의 `llm_calls_remaining` 이 brain 호출 후 갱신되게 연결한다
- **task 3 전체 점검**: 모든 화면에 데모 고지 배너가 보이는가, UI_GUIDE 안티패턴이 없는가,
  `web/src/` 안에 `server/agents/*`·`server/mydata/*` 에서 복사해 온 금융 데이터 값이 없는가.
  마지막 항목은 실제로 확인하라: `grep -rn "498\|4980000\|110-\|사기계좌" web/src` 로
  하드코딩된 금융 값이 없는지 본다(테스트 픽스처는 예외 — 테스트 안에서만 쓰인다면 괜찮다).

### 5. 테스트 (먼저 작성한다)

`web/src/components/ResponsePlan.test.tsx`, `web/src/components/AskBrain.test.tsx`,
`web/src/components/CompletionSummary.test.tsx`:

- `vi.mock("@/lib/api")` 로 대역화한다
- 최소 다음을 덮어라:
  1. 대응 플랜은 렌더만으로는 호출되지 않고, 버튼을 눌러야 `getResponsePlan` 이 호출된다
  2. 호출 후 `llm_calls_remaining` 이 화면에 반영된다
  3. `askBrain` 이 503 `brain_unavailable` 로 실패하면 안내가 보이고, 다른 영역(완료 요약)은 그대로 렌더된다
  4. 빈 질문으로는 `askBrain` 이 호출되지 않는다
  5. 완료 요약이 접수된 기관 수·접수번호를 Work 데이터에서만 만든다 (지어낸 수치가 없다)

## Acceptance Criteria

```bash
cd web && npm run lint && npm run build && npm test
```

추가로 백엔드 테스트가 여전히 통과하는지 확인한다 (이 step 은 서버를 건드리지 않으므로 그대로여야 한다):

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 컴포넌트는 `web/src/components/` 인가? 상태 라이브러리를 추가하지 않았는가?
   - ADR-003 — brain 은 읽기·종합 전용이며 화면이 그 응답으로 실행을 트리거하지 않는가?
   - CLAUDE.md CRITICAL 규칙(데모 배너·데이터 이원화·응답은 데이터)을 위반하지 않았는가?
3. 결과에 따라 `phases/3-web-user/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- **brain 응답을 화면의 실행 경로로 쓰지 마라.** 응답 텍스트로 버튼·링크·후속 API 호출을 만들지 마라.
- **LLM 호출을 자동으로 발생시키지 마라** — 대응 플랜·질문 모두 사용자의 명시적 클릭에서만.
  이유: 세션당 8회 제한이고, 심사자가 쓸 예산이다.
- **503(brain 불가) 상태에서 다른 화면을 막지 마라.**
- **완료 화면의 대비 수치를 지어내지 마라.** PRD 에 있는 정성 문구와 서버가 준 값만 쓴다.
- **서버 코드를 수정하지 마라.** 이 step 은 web 전용이다. 서버 변경이 필요해 보이면 멈추고
  `blocked_reason` 에 무엇이 왜 필요한지 적어라.
- **`server/agents/*`·`server/mydata/*` 를 읽거나 그 값을 web 에 복사하지 마라** (ADR-004).
- 기존 테스트를 깨뜨리지 마라.
