# Step 5: journey-e2e

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/PRD.md` — 심사자 여정
- `/docs/UI_GUIDE.md`
- `/docs/DEVELOPMENT.md` — 전체 검증 기준
- `server/tests/test_web_contract.py` — 여정을 돌며 실제 응답을 `web/src/fixtures/*.json` 으로
  캡처하고 키·타입 구조를 대조하는 잠금장치다. 이 step 이 계좌이동 여정을 여기에 더한다.
- `server/tests/test_second_workflow.py` — 직전 step 이 만든 계좌이동 서버 여정. 화면 여정은
  이것의 사용자 관점이다.
- `web/src/fixtures/*.json` 전체 — 손으로 만든 것이 하나도 없다. 전부 서버 응답의 사본이다.
- `web/src/components/SessionWorkspace.tsx`, `DiagnosisCard.tsx`, `ConsentCard.tsx`,
  `MandateCard.tsx`, `WorkBoard.tsx`, `ActivityPanel.tsx`
- `web/src/components/SessionWorkspace.test.tsx` — 사기 여정 통합 테스트가 이미 있다. 같은 방식으로
  계좌이동 여정을 더한다.
- `web/src/types/api.ts`

## 배경

step 0~1 이 화면을 workflow 중립으로 만들었고(진단 카드 목록, 선택지 없는 동의), step 2~4 가
계좌이동을 서버에서 끝까지 돌 수 있게 만들고 허브 diff 0 을 증명했다. 남은 것은 **심사자가 화면에서
그것을 볼 수 있는가** 다.

이 저장소에는 "web 테스트는 전부 초록불인데 화면은 크래시한다"가 실제로 일어난 이력이 있다. 원인은
테스트가 서버 응답을 손으로 흉내 낸 픽스처를 썼기 때문이고, 그래서 지금 모든 web 테스트는
`web/src/fixtures/*.json`(서버가 직접 만든 응답)만 쓴다. **이 step 도 그 규칙을 따른다.**

## 작업

### 1. `server/tests/test_web_contract.py` 에 계좌이동 여정 추가

기존 사기 여정 캡처는 그대로 두고, 계좌이동 여정에서 web 이 실제로 부르는 응답을 캡처한다.
최소한 아래가 필요하다. 파일명은 기존 명명 방식을 따르라.

- 진단 응답(카드 2장이 함께 들어 있는 것)
- 계좌이동 workflow 의 동의 카드 (`choice` 가 `null` 인 것)
- 계좌이동 동의 승인 결과
- 계좌이동 위임장
- 계좌이동 디스패치 시작 결과
- 계좌이동 완료 시점의 Work 목록

캡처와 대조 규칙은 기존 그대로다 — 값이 아니라 **키·타입 구조**를 비교하고,
`BATON_WRITE_WEB_FIXTURES=1` 일 때만, 그것도 구조가 달라진 파일만 덮어쓴다.

```bash
BATON_WRITE_WEB_FIXTURES=1 .venv/bin/python -m pytest server/tests/test_web_contract.py -q
```

### 2. web — 계좌이동 여정이 화면에서 돈다

step 1 이 이미 카드 목록과 "선택지 없는 동의"를 만들어 놓았다. 이 step 은 그 경로가 두 번째
workflow 에서 실제로 성립하는지 확인하고, 성립하지 않는 곳만 고친다.

확인할 것:
- 진단 카드가 2장 뜨고, 계좌이동 카드에는 사기 전용 상세(신호·기준선·거래)가 뜨지 않는다.
- 계좌이동 카드를 고르면 그 workflow 의 동의 카드가 뜨고 **라디오 버튼이 없다.**
- 동의 → 위임장 → 실행 → 완료가 끝까지 이어진다.
- 위임장 문장이 계좌이동 step 2개(`terminate`·`register`)로 만들어진다. `MandateCard` 는 동의
  카드의 `steps` 에서 문장을 만들도록 이미 바뀌어 있으니 하드코딩이 남아 있지 않은지 확인하라.
- 활동 패널에 계좌이동 위임이 그려지고, 은행B 가 **capability 로 발견됐다**는 것이 읽힌다.

고칠 것이 나오면 **그 컴포넌트만** 외과적으로 고쳐라. 사기 여정의 화면을 바꾸지 마라.

### 3. `web/src/components/SessionWorkspace.test.tsx` 에 계좌이동 여정 통합 테스트

기존 사기 여정 통합 테스트 옆에 계좌이동 여정 하나를 더한다. `web/src/fixtures/*.json` 만으로
아래를 단언한다:

- 진단 카드 2장이 뜬다
- 계좌이동 카드를 고르면 선택지 없는 동의 카드가 뜬다
- 동의 → 위임장 → 실행 → 완료까지 이어진다

**픽스처를 손으로 만들지 마라.** 경계 상황이 필요하면 픽스처 항목에서 파생시켜라
(`{...fixtureItem, status: "failed"}` 같은 방식). 기존 테스트가 쓰는 방법이다.

### 4. 전체 검증

`docs/DEVELOPMENT.md` 의 전체 검증을 돌린다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
npm run lint
npm run test
npm --prefix web run build
```

그리고 허브 diff 0 이 이 step 이후에도 유지되어야 한다 — 아래 출력이 비어야 한다.

```bash
git diff --name-only baton/before-transfer HEAD -- server/orchestrator/ \
  | grep -v '^server/orchestrator/capabilities.py$' \
  | grep -v '^server/orchestrator/workflows/account_transfer.py$'
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - 모든 사용자 화면에 "데모 서비스 — 실제 피해 시 112·1332" 고지가 유지되는가?
   - web 이 서버 응답을 흉내 낸 손작성 픽스처를 새로 만들지 않았는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md 비협상 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/8-second-workflow/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `server/orchestrator/` 를 수정하지 마라. 이유: 이 task 의 성공 기준인 diff 0 이 마지막 step 에서
  깨지면 아무 의미가 없다. 화면 문제를 서버 응답을 바꿔 해결하고 싶어지면, 그것은 앞 step 의
  일반화가 덜 된 것이므로 고치지 말고 `status: "error"` 로 보고하라.
- 손으로 만든 픽스처를 새로 만들지 마라. 이유: "테스트는 초록불인데 화면은 크래시"가 이 저장소에서
  실제로 일어났고, 그 함정을 없애려고 모든 픽스처를 서버 캡처로 바꿨다.
- 사기 여정의 화면·문구·컴포넌트 구조를 바꾸지 마라. 이유: 이미 검증된 심사자 여정이다.
- 새 이벤트 타입이나 새 Work 상태를 만들지 마라. 이유: 계좌이동은 기존 lifecycle 안에서 돌아야
  한다. 돌지 않는다면 그것은 설계 결함이며 보고할 사실이다.
- 기존 테스트를 깨뜨리지 마라.
