# Step 4: journey-integration

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/PRD.md` — 심사자 여정
- `/docs/ARCHITECTURE.md`
- `/docs/DEVELOPMENT.md` — 전체 검증 기준
- `web/src/fixtures/*.json` 전체 20개 — step 0 이 서버에서 캡처한 실제 응답
- `server/tests/test_web_contract.py` — 그 픽스처를 지키는 잠금장치
- `server/tests/test_journey.py` — 서버가 이미 증명한 여정. 화면 여정은 이것의 사용자 관점이다.
- `web/src/components/SessionWorkspace.tsx` 와 step 1~3 에서 바뀐 컴포넌트 전부
- 아래 테스트 파일 15개 — 이 step 이 정리할 대상

## 배경

이 task 는 "web 테스트는 전부 초록불인데 화면은 크래시한다"에서 시작했다. 원인은 테스트가 서버
응답을 손으로 흉내 낸 픽스처를 썼기 때문이다. step 0~3 이 계약을 맞췄으니, 이 step 은 **그 함정
자체를 없앤다**: 서버 응답을 흉내 낸 손작성 픽스처를 0개로 만들고, 한 화면 여정이 끝까지 도는 것을
테스트로 못 박는다.

## 작업

### 1. 여정 통합 테스트 — `SessionWorkspace.test.tsx`

`web/src/fixtures/*.json` 만으로 아래 여정이 한 테스트 안에서 끝까지 진행되어야 한다. 각 단계에서
무엇이 화면에 나타나는지 단언하라.

| 단계 | 넣는 픽스처 | 화면에서 확인할 것 |
|---|---|---|
| 진단 | `session.json`, `diagnosis.json` | 진단 카드와 이상거래 요약 |
| 역할 기반 동의 | `consent-card.json`, `inbox-consent.json` | step 4개. `suspend` 가 기관명이 아니라 역할(`은행A가 확인한 수취은행`)로 표시된다 |
| 동의 승인 | `granted-consent.json`, `inbox-mandate.json` | 위임장 카드가 열린다 |
| mandate | `issued-mandate.json`, `dispatch-started.json` | 위임 범위가 문장으로 그려지고 실행이 시작된다 |
| 실행 | `events.json` 의 이벤트를 순차 주입 | 활동 패널에 기관별 진행이 쌓인다 |
| agent discovery | 같은 이벤트 흐름 | `bank-b` 가 `relief_claim` 응답에서 발견됐음이 타임라인에 보인다 |
| input-required | `works-awaiting-input.json`, `inbox-input-required.json` | 인박스에 항목이 뜨고 카드가 열리며 입력 필드가 없다 |
| 추가 동의 | 승인 클릭 | `resumeWork(..., true)` 가 불린다 |
| 같은 A2A task 재개 | `events.json` 의 `task_resumed` | `input_requested` 와 **같은 `a2a_task_id`** 로 재개됐음이 타임라인에서 읽힌다 |
| completed | `works-completed.json`, `inbox-completed.json` | 완료 요약에 접수 기관 수와 접수번호가 나온다 |

"같은 `a2a_task_id` 로 재개"가 화면에서 읽히지 않으면 `ActivityPanel` 의 해당 요약을 보강하라.
이것이 A2A 를 단발 RPC 가 아니라 Task lifecycle 로 쓴다는 유일한 화면 증거다.

### 2. 손작성 contract 픽스처 0개

아래 15개 파일이 `@/types/api` 의 타입을 흉내 내 손으로 쓴 객체를 갖고 있다. 전부
`web/src/fixtures/*.json` 에서 오도록 바꾼다.

```
ActivityPanel.test.tsx      AgentRegistry.test.tsx     CompletionSummary.test.tsx
ConsentCard.test.tsx        CorpStats.test.tsx         CorpWorkflow.test.tsx
DiagnosisCard.test.tsx      Inbox.test.tsx             ProfileSummary.test.tsx
RequestInbox.test.tsx       SessionWorkspace.test.tsx  WorkBoard.test.tsx
lib/corp-events.test.ts     lib/event-labels.test.ts   lib/useEvents.test.ts
```

기준은 이렇다:

- **픽스처에 있는 시나리오는 픽스처를 그대로 쓴다.**
- **픽스처에 없는 경계 상황**(실패한 위임, 빈 목록, 철회된 위임장 등)은 픽스처 항목에서
  파생시킨다 — `{...works[0], status: "failed"}` 처럼. 키 구조가 서버에서 온 것이므로 계약이
  바뀌면 같이 깨진다. 처음부터 손으로 쓴 객체와는 다르다.
- `due-date`·`detail`·`brain-error`·`session-storage` 테스트처럼 API 응답과 무관한 순수 로직
  테스트는 대상이 아니다. 건드리지 마라.

### 3. 기업 콘솔 확인

`registry.json`·`requests.json`·`stats.json`·`registration-rejected.json` 으로 기업 화면도 실제 응답
위에서 도는지 확인한다. task 6 은 서버만 바꿨으므로 기업 화면에도 계약 불일치가 남아 있을 수 있다.
발견하면 이 step 에서 고치고 summary 에 적어라.

## Acceptance Criteria

```bash
npm run lint
npm run test
npm --prefix web run build
.venv/bin/python -m pytest -q
```

추가로, 손작성 픽스처가 0개인지 기계적으로 확인한다.

```bash
# 위 15개 테스트 파일이 모두 fixtures 를 import 하는지
grep -L "@/fixtures/" web/src/components/{ActivityPanel,AgentRegistry,CompletionSummary,ConsentCard,CorpStats,CorpWorkflow,DiagnosisCard,Inbox,ProfileSummary,RequestInbox,SessionWorkspace,WorkBoard}.test.tsx web/src/lib/{corp-events,event-labels,useEvents}.test.ts
# 출력이 비어 있어야 한다
```

## 검증 절차

1. 위 AC 커맨드를 실행한다. 마지막 `grep -L` 출력이 비어 있어야 한다.
2. 여정 통합 테스트가 위 표의 10단계를 모두 단언하는지 직접 확인한다. 렌더가 성공하는 것만으로는
   부족하다 — 각 단계에서 **무엇이 보이는지**를 단언해야 한다.
3. 서버 계약을 일부러 깨서 잠금장치가 작동하는지 확인한다:
   `web/src/fixtures/consent-card.json` 의 `steps` 키 이름을 임시로 바꾸고
   `.venv/bin/python -m pytest server/tests/test_web_contract.py -q` 가 **빨간불**이 되는지 본 뒤 되돌린다.
4. 아키텍처 체크리스트:
   - 사용자 보드와 기업 요청함이 같은 Work·audit 스트림을 보는가?
   - 모든 사용자 화면에 "데모 서비스 — 실제 피해 시 112·1332" 고지가 남아 있는가?
   - 새 의존성을 추가하지 않았는가?
5. 결과에 따라 `phases/7-web-contract/index.json` 의 step 4 를 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 테스트를 통과시키려고 `web/src/fixtures/*.json` 을 고치지 마라. 이유: 픽스처가 화면에 맞춰
  움직이는 순간 이 task 전체가 무의미해진다. 픽스처가 틀렸다고 판단되면
  `BATON_WRITE_WEB_FIXTURES=1` 로 서버에서 다시 생성하고, 그래도 다르면 summary 에 적어라.
- `server/orchestrator/**` 를 수정하지 마라. 이유: 서버 동작 변경은 이 task 의 범위가 아니다.
  `dispatch.py`·`main.py` 의 `FRAUD_TYPES` 지역 import 같은 알려진 부채는 다음 task 소관이다.
- 두 번째 workflow 를 추가하지 마라. 이유: `workflows.PayloadContext` 가 `transaction`·`fraud_type` 을
  필수로 갖고 `main.py` 가 진단 Work 와 사기 유형을 전제하므로, workflow 추가는 서버 일반화가
  선행되어야 하는 별도 작업이다.
- 여정 테스트를 통과시키려고 단언을 지우거나 약화하지 마라. 이유: 이 step 의 산출물은 통과한
  테스트가 아니라 **화면이 실제 응답 위에서 끝까지 돈다는 증거**다.
- 기존 테스트를 깨뜨리지 마라.
