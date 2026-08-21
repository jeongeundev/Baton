# 모의 마이데이터 서버 (`server/mydata`)

금융분야 마이데이터 **표준 API 공개 규격의 응답 형식을 따르는 합성 데이터 서버**다 (ADR-010).
편의를 위해 단순화한 자체 JSON 을 반환하지 않는다 — 규격 형식이라야 "실전환 시 엔드포인트만 교체"라는
주장이 성립한다.

**모든 데이터는 합성이다.** 실존 인물·실제 계좌번호·실제 금융사 실명을 쓰지 않는다.
은행명은 가명("은행A"·"은행B")이다.

## 규격 출처 (금융분야 마이데이터 테스트베드 API 가이드, 모두 조회일 2026-08-21)

| 문서 | 확인한 버전·시행일 | URL |
|---|---|---|
| 마이데이터 표준 API 기본 규격 | — | <https://developers.mydatakorea.org/mdtb/apg/dgi/bas/FSAG0101> |
| 인증 API 규격 — 개별인증-002 접근토큰 발급 | v2, 시행 2025-10-24 | <https://developers.mydatakorea.org/mdtb/apg/mac/bas/FSAG0201?id=7> |
| 정보제공 API 규격 — 은행 업권 (은행-001·은행-004) | v2, 시행 2025-09-30 | <https://developers.mydatakorea.org/mdtb/apg/mac/bas/FSAG0404?id=1> |

> ADR-010 은 규격을 `v240930` 으로 적었으나, 2026-08-21 기준 포털이 게시한 은행 업권 규격은
> **v2(시행 2025-09-30)** 이고 경로 접두사도 `/v1` 이 아니라 `/v2` 다. 구현은 실제로 확인한 현행 규격을 따른다.

## 구현한 라우트 (데모에 필요한 최소 — ADR-010 트레이드오프)

| 규격 API | 메서드·경로 | 용도 |
|---|---|---|
| 개별인증-002 접근토큰 발급 | `POST /v2/oauth/2.0/token` | 동의 화면 이후 접근토큰 수령 |
| 은행-001 계좌 목록 조회 | `GET /v2/bank/accounts` | 전송요구한 계좌 목록 |
| 은행-004 수신계좌 거래내역 조회 | `POST /v2/bank/accounts/deposit/transactions` | 이상거래 진단의 입력 |

오케스트레이터 앱에 `/mydata` 로 마운트되므로 실제 주소는 `/mydata/v2/...` 다 (ARCHITECTURE).

## 규격에서 그대로 가져온 것

- **표현 규격**: JSON · UTF-8 · snake_case · ISO 4217 통화코드 · REST(GET·POST)
- **URI 계층**: `<base path>/<version>/<industry>/<resource>` (업권코드 `bank`)
- **공통 요청 헤더**: `Authorization`(aNS 1500) · `x-api-tran-id`(AN 25) · `x-api-type`(aNS 12)
- **공통 응답 필드**: `rsp_code`(aN 5) · `rsp_msg`(AH 450). 단 OAuth 2.0 API 는 예외로 이 두 필드를 쓰지 않는다
- **페이징(Cursor-Based)**: `limit`(최대 500) · `next_page`(aNS 1000, 마지막 페이지면 미회신) · `search_timestamp`(N 14)
- **은행-001 응답**: `search_timestamp` · `next_page` · `account_cnt` · `account_list[account_num, is_consent,
  seqno, is_foreign_deposit, prod_name, is_minus, account_type, account_status]`
- **은행-004 요청**: `org_code` · `account_num` · `seqno` · `from_date` · `to_date` · `next_page` · `limit`
- **은행-004 응답**: `trans_cnt` · `trans_list[trans_dtime, trans_no, trans_type, trans_class, currency_code,
  trans_amt, balance_amt, paid_in_cnt, trans_memo]`. `trans_dtime` 은 `YYYYMMDDhhmmss`
- **`trans_type` 코드값**: `01` 신규 · `02` 출금 · `03` 입금 · `04` 정정(입금) · `05` 정정(출금) ·
  `06` 출금취소(입금) · `07` 입금취소(출금) · `98` 기타(입금) · `99` 기타(출금)
- **접근토큰 발급**: `application/x-www-form-urlencoded` 요청(`org_code`·`grant_type`·`code`·`client_id`·
  `client_secret`·`redirect_uri`) → `token_type`("Bearer" 고정) · `access_token` · `expires_in` ·
  `refresh_token` · `refresh_token_expires_in` · `scope`

## 확인하지 못한 것 → 데모 임의값

아래 값들은 별첨(비공개 문서)에만 있어 1차 자료로 확인하지 못했다. **형식(타입·길이)만 규격을 지키고
값은 데모 임의값이며, 여기에 그 사실을 명시한다** — 그럴듯하게 지어낸 값을 규격인 척 쓰지 않는다.

| 항목 | 규격상 타입 | 데모 값 | 사유 |
|---|---|---|---|
| `rsp_code` 정상/오류 코드값 체계 | aN(5) | 정상 `00000`, 인증 실패 `40101`, 대상 없음 `40402` | 기본 규격이 "[별첨1] 참조"라고만 하고 코드표를 게시하지 않음 |
| `account_type` 코드값 | aN(4) | `1000`(수시입출금) · `1100`(적금) | 은행 업권 규격이 "첨부3. 계좌번호별 구분 코드" 참조라고만 하고 코드표 미게시 |
| `account_status` 코드값 | aN(2) | `01`(정상) | 위와 같음 |
| `org_code` 채번 규칙 | aN(10) | `B010000001` | 기관코드 부여 규칙 미공개 |
| `x-api-tran-id` 채번 규칙(25자리 구성) | AN(25) | 서버가 임의 채번 | 기본 규격에 구성 설명 없음 |
| `scope` 값 | aNS(128) | `bank` | 전송요구 scope 값 목록 미확인 |
| 거래목록 정렬 순서 | — | 과거→현재 오름차순 | 규격에 정렬 규정 없음 |
| `next_page` 커서의 내부 형식 | aNS(1000) | 목록 인덱스 문자열 | 규격은 "다음 페이지 기준개체" 라고만 규정 |

## 데모 단순화 (모의 인증 — ADR-010)

- mTLS·실제 OAuth 인가코드 발급은 구현하지 않는다. 인가코드·클라이언트 자격증명은 데모 고정값이다.
- `x-api-tran-id`·`x-api-type` 은 규격상 필수 헤더지만 검증하지 않는다. `x-api-tran-id` 는 있으면 응답
  헤더로 되돌려주고, 없으면 서버가 채번한다.
- `org_code`·`client_id`·`client_secret`·`redirect_uri` 는 존재만 확인한다 (정보제공자가 1곳뿐인 데모).
- **다만 접근토큰 게이트는 실제로 동작한다** — 토큰 없이 계좌 목록·거래내역을 조회하면 거부된다.
  동의 없이 데이터가 나가지 않는다는 것이 이 프로젝트의 서사이므로, 모의라도 이 게이트는 실물이다.

## 합성 데이터 (`data/*.json`)

- **절대 시각을 저장하지 않는다.** 상대 오프셋(`days_ago`)·시각·금액·적요만 두고 조회 시점(`now`)
  기준으로 조립한다 — 심사 기간 중 어느 날 접속해도 "오늘 오후"가 성립해야 하기 때문이다.
  조립 함수는 `now` 를 인자로 받으므로 테스트는 결정론적이다.
- 평소 패턴: 급여 입금·월세·통신요금·카드대금·생활비 이체 등 금액대와 시간대가 일관된 정기 거래 25건.
- 이상거래 1건: **조회일 당일 14:02 · 4,980,000원 출금**(PRD 시나리오). 은행A 에이전트가 보유한 같은
  거래(`server/agents/bank_a/data/accounts.json` 의 `tr-today-01`)와 날짜·시각·금액을 맞춘 값이다.
  기준 시각이 14:02 이전이면 당일의 미래 시각이 되지만, 은행A 의 동일 거래와 날짜가 어긋나는 쪽이
  데모에 더 해로우므로 앞당기지 않는다.
