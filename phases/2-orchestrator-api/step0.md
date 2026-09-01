# Step 0: identity-profile

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md`
- `/docs/adr/README.md` — 특히 ADR-004(데이터 이원화), ADR-010(마이데이터 규격 호환)
- `/docs/PRD.md` — 「MVP 제외 사항」의 고지 문구
- `server/mydata/README.md` — 규격 출처표·「확인하지 못한 것」·합성 데이터 절
- `server/mydata/server.py`, `server/mydata/__init__.py`, `server/mydata/data/*.json`
- `server/orchestrator/profile.py` — 마이데이터 수신·암호화·마스킹의 유일한 지점
- `server/orchestrator/minimize.py` — `AGENT_FIELD_SCOPES`. 신원 필드가 어느 에이전트로 나가는지 여기서 정해진다
- `server/tests/test_server.py`, `server/tests/test_profile.py`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 배경

에이전트들이 요구하는 신청서 필드에는 마이데이터 거래내역만으로는 채울 수 없는 것이 있다:
피해자 이름·생년월일·주소·유선전화·휴대전화·이메일(별지 제1호서식), 그리고 명의도용 차단
등록에 필요한 주민등록번호(pd.fss.or.kr 수집 항목)다. 지금 이 값들은 `server/tests/test_dispatch.py`
안에 테스트 상수로만 존재하고, 실행 경로에는 조달 수단이 없다.

이 step 에서 그 조달 경로를 만든다. 결정: **모의 마이데이터 서버에 신원 조회 라우트를 추가하고,
orchestrator 는 HTTP 로만 받아 암호화 보관한다.**

## 작업

### 1. 규격 조사가 먼저다

`https://developers.mydatakorea.org` 의 마이데이터 표준 API 규격에서 **개인 신원 정보(이름·생년월일·
주소·연락처) 조회에 해당하는 표준 API 가 있는지** 확인하라. WebFetch/WebSearch 를 사용하고, 조회일을
기록하라.

- **있으면**: 그 규격의 경로·요청 파라미터·응답 필드명을 그대로 따른다. `server/mydata/README.md`
  「규격 출처」 표에 행을 추가한다.
- **없으면**(가능성이 높다 — 정보제공자는 이미 고객을 알고, 마이데이터 사업자는 자체 회원 정보로
  신원을 안다): 표준 라우트인 척하지 마라. 경로를 `/demo/` 로 시작하는 **명시적 비표준 라우트**로
  만들고(예: `POST /demo/account-holder`), `server/mydata/README.md` 에 **「표준에 없는 데모 전용
  라우트」 절을 새로 만들어** ① 왜 표준에 없는지 ② 실서비스에서는 이 값이 어디서 오는지(마이데이터
  사업자의 회원 정보) ③ 그래서 이 라우트는 규격 호환 주장의 근거가 아니라는 점을 적는다.

이 구분이 ADR-010 의 "실전환 시 엔드포인트만 교체" 주장을 지킨다. 데모 편의를 규격인 양 적으면
기획서의 핵심 주장 하나가 거짓이 된다.

### 2. `server/mydata` — 신원 조회 라우트

- 합성 신원은 `server/mydata/data/account_holder.json` **안에만** 둔다. 다른 곳에 같은 값을 복사하지 마라.
- 값은 실존 인물과 무관한 합성값이고, 은행A 의 mock 고객(`server/agents/bank_a/data/accounts.json`
  의 `customer.holder`)과 **이름·계좌번호가 일치**해야 한다 — 진단에서 지목한 이체를 은행A 가 자기
  데이터에서 찾아야 하기 때문이다.
- 주민등록번호는 형식만 맞는 임의값이다. `server/mydata/README.md` 에 "실제 마이데이터 표준은 주민
  등록번호를 제공하지 않는다. 데모에서 명의도용 차단 등록(pd.fss.or.kr 수집 항목)을 시연하기 위한
  값이다"를 명시하라.
- **접근토큰 게이트는 계좌·거래내역과 동일하게 적용한다** — 토큰 없이 호출하면 401 + `rsp_code`.
  모의 인증이어도 게이트는 실물이라는 기존 설계를 따른다.
- 기존 라우트의 응답 형식 관례(`rsp_code`·`rsp_msg`, `x-api-tran-id` echo)를 그대로 따르되, 비표준
  라우트라면 그 사실을 README 에 적은 대로만 한다.

### 3. `server/orchestrator/profile.py` — 신원 수신·보관·마스킹

- `fetch_profile()` 에 신원 조회 콜을 추가한다. 경로 상수는 기존 `TOKEN_PATH`·`ACCOUNTS_PATH`·
  `TRANSACTIONS_PATH` 와 같은 자리에 선언한다.
- 반환 프로필에 `holder` 섹션을 추가한다: 이름·생년월일·주소·유선전화·휴대전화·이메일·주민등록번호.
- 신원 조회가 실패하면 `MydataError` 다. **빈 신원으로 대체하지 마라** — 이름 없이 접수된 피해구제
  신청은 사용자가 받았다고 믿는 것을 받지 못하게 만든다.
- `masked_profile()` 에 신원을 추가하되 마스킹한다: 이름은 가운데 글자 마스킹(`김*현`), 생년월일은
  연도까지만, 주소는 시·구까지, 전화번호는 뒤 4자리 마스킹.
- **주민등록번호는 `masked_profile()` 의 반환값에 어떤 형태로도 넣지 마라**(마스킹한 형태도 안 된다).
  이 값이 화면으로 나가는 유일한 경로는 없다 — 사용처는 credit-guard 위임 payload 뿐이고, 그것은
  `minimize` 가 강제한다.
- `_received_fields()` 는 값 없이 필드명만 남기는 함수다. 신원 필드도 같은 규칙으로 포함시킨다.

### 4. 테스트 (TDD — 먼저 작성한다)

- `server/tests/test_server.py`: 토큰 없는 신원 조회 거부, 토큰 있는 조회의 응답 형식, 합성 값이
  `data/account_holder.json` 에서 온다는 것.
- `server/tests/test_profile.py`: 신원이 포함된 프로필 저장·복호화, `masked_profile` 이 주민등록번호를
  **포함하지 않는다**는 것(문자열 검색으로 증명하라 — 키 존재 여부만 보면 중첩에 숨은 값을 놓친다),
  마스킹 형식, 신원 조회 실패 시 `MydataError`.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

기존 161+ 테스트가 모두 통과하고, 새 테스트가 추가되어 있어야 한다.

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? (특히 ADR-004 — orchestrator 가 `server.mydata` 를
     import 하지 않고 HTTP 로만 대화하는가)
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 다음 step 이 알아야 할 것을 담아라: 추가한 라우트 경로, 표준 API 유무 조사 결과,
`holder` 섹션의 필드명, 마스킹 규칙.

## 금지사항

- `server/orchestrator/` 에서 `server.mydata` 를 import 하지 마라. 이유: ADR-004 의 데이터 이원화를
  코드 구조로 증명하는 것이 이 프로젝트의 주장이다. HTTP 로만 대화하라.
- 신원 합성 데이터를 `server/mydata/data/` 밖에 두지 마라. 이유: 같은 값이 두 곳에 있으면 어느
  쪽이 진짜인지 알 수 없고, 데이터 소유 경계가 무너진다.
- 표준에 없는 라우트를 표준 경로 형태(`/v2/...`)로 만들지 마라. 이유: ADR-010 의 규격 호환 주장이
  검증 불가능해진다.
- 주민등록번호를 감사 로그·화면용 마스킹 프로필·Work detail 에 넣지 마라. 이유: 최소화 필터가
  막는 값을 다른 경로로 흘리면 안전장치가 무의미해진다.
- 기존 테스트를 깨뜨리지 마라.
