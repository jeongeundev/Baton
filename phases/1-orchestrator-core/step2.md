# Step 2: profile

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md` — **CRITICAL: mock 데이터는 소유 디렉토리 내부에만**
- `/docs/adr/README.md` — ADR-004(데이터 이원화), ADR-010(모의 마이데이터 서버는 표준 API 규격 호환)
- `/docs/ARCHITECTURE.md` — 「데이터 흐름」의 [검진] 단계, 「핵심 원칙」의 데이터 이원화
- `/server/mydata/server.py` — 라우트 3개의 요청/응답 **규격**(경로·필드명·인증 헤더·페이징)
- `/server/mydata/README.md` — 규격 출처와 데모 임의값 표
- **이전 step 산출물**: `/server/orchestrator/db.py`(`profiles` 테이블), `/server/orchestrator/audit.py`, `/server/tests/conftest.py`
- `/server/tests/test_server.py` — mydata 라우트를 어떻게 호출하는지 (테스트 작성 참고)

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

`server/orchestrator/profile.py` 하나를 만든다. 이 파일은 ADR-004 가 코드로 지켜지는 지점이다 — **마이데이터 서버와는 HTTP 로만 대화한다.**

### 1) 마이데이터 수신

```python
MYDATA_MOUNT_PATH = "/mydata"
TOKEN_PATH = "/v2/oauth/2.0/token"
ACCOUNTS_PATH = "/v2/bank/accounts"
TRANSACTIONS_PATH = "/v2/bank/accounts/deposit/transactions"

async def fetch_profile(*, base_url: str, authorization_code: str,
                        http_client: httpx.AsyncClient, lookback_days: int = 90) -> dict: ...
```

- 3콜 순서: 접근토큰 발급(`application/x-www-form-urlencoded`) → 계좌 목록(GET, `Authorization: Bearer`) → 거래내역(POST, JSON body). 규격 필드명은 `server/mydata/server.py` 에서 **읽어서 확인하되, 상수는 이 파일에 직접 선언한다**(아래 금지사항).
- 데모 자격증명은 이 파일의 모듈 상수로 둔다(실서비스에서는 마이데이터 사업자 등록 시 발급받는 값이라는 주석을 달아라):
  `client_id="batondemoclientid"`, `client_secret="batondemoclientsecret"`, `redirect_uri="http://localhost:3000/mydata/callback"`, `org_code="B010000001"`, `grant_type="authorization_code"`.
  인가코드는 **인자로 받는다** — 동의 화면이 넘겨주는 값이기 때문이다(데모 값은 `baton-demo-consent-code`).
- 거래내역 조회 기간은 오늘부터 `lookback_days` 전까지(`YYYYMMDD`), `limit` 은 규격 최대 500, `next_page` 가 있으면 끝까지 순회해 합친다.
- 실패(HTTP 4xx/5xx, `rsp_code` 이상)는 `MydataError` 하나로 올린다. 조용히 빈 프로필을 돌려주지 마라.
- 반환하는 **요약 프로필**의 구조:

```python
{
  "org_code": str, "institution_name": str,
  "accounts": [{"account_num": str, "prod_name": str, "account_type": str, "account_status": str, "seqno": str}],
  "primary_account_num": str,          # 거래내역이 조회된 입출금 계좌
  "transactions": [ ...규격 필드 그대로... ],
  "period": {"from_date": str, "to_date": str},
  "fetched_at": str,                   # ISO8601
}
```

### 2) 암호화 저장 (AES-GCM)

```python
ENCRYPTION_KEY_ENV = "BATON_ENCRYPTION_KEY"    # base64 인코딩된 32바이트

def save_profile(session_id: str, profile: dict) -> None: ...
def load_profile(session_id: str) -> dict | None: ...
def masked_profile(session_id: str) -> dict | None: ...
```

- `cryptography.hazmat.primitives.ciphers.aead.AESGCM` 사용(의존성에 이미 있다). nonce 12바이트 랜덤, 레코드마다 새로 만들고 `profiles.nonce` 에 저장.
- 키가 환경변수에 없으면 프로세스 수명 동안 쓸 키를 1회 생성하고 **`logger.warning` 으로 "재기동하면 기존 프로필을 복호화할 수 없다"를 남긴다**. 기동을 실패시키지 마라 — 데모 세션 단위 데이터라 재생성이 가능하다.
- `save_profile` 은 같은 session 을 덮어쓴다(upsert).
- `masked_profile` 은 **화면에 나가는 형태**다: 기관명, 계좌 목록(계좌번호는 앞 3 + 뒤 4 만 남기고 마스킹, 상품명), 거래 **건수와 기간**, `fetched_at`. **거래 내역 상세는 포함하지 않는다** — 허브는 최소만 보여준다. 상세가 필요한 진단은 `load_profile` 을 쓴다.
- 마스킹 헬퍼는 이 파일에 직접 둔다(6줄). `server/agents/**` 의 마스킹 함수를 import 하지 마라 — 에이전트 내부 구현에 orchestrator 가 묶이면 ADR-004 의 경계가 흐려진다.

### 3) 감사 기록

수신 성공 시 `audit.record(type=MYDATA_RECEIVED, actor="hub", detail=...)`. detail 에는 **값이 아니라 사실만** 넣는다: 기관명, 계좌 수, 거래 건수, 조회 기간, 받은 필드명 목록. 계좌번호·거래 상대·금액을 audit 에 넣지 마라 — 감사 로그는 사용자에게 그대로 노출된다.

`.env.example` 에 `BATON_ENCRYPTION_KEY=` 한 줄을 추가하라(주석: 비우면 프로세스마다 임시 키 생성).

### 4) 테스트 — `server/tests/test_profile.py`

`httpx.ASGITransport` 로 `server.run.create_root_app()` 에 직접 붙여 실제 HTTP 왕복을 검증한다(포트를 열 필요는 없다). 최소한 다음을 증명하라:

- `fetch_profile` 이 계좌 2건과 거래 내역(당일 14:02 · 4,980,000원 출금 포함)을 받아 온다.
- 잘못된 인가코드면 `MydataError`.
- 저장 후 `profiles` 테이블의 `ciphertext` 안에 계좌번호 문자열(`1102345678901`)의 바이트가 **없다**.
- `save_profile` → `load_profile` 왕복이 원본과 같다(한글 포함).
- `masked_profile` 결과에 원문 계좌번호가 없고 거래 상세가 없다.
- `BATON_ENCRYPTION_KEY` 가 없어도 저장·복호화가 되고 경고 로그가 남는다.
- audit `MYDATA_RECEIVED` 의 detail 에 계좌번호·금액이 들어 있지 않다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? — 특히 `grep -rn "mydata.data\|mydata import\|from server.mydata" server/orchestrator/` 가 비어 있어야 한다.
3. 결과에 따라 `phases/1-orchestrator-core/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `server/mydata/**` 의 데이터 파일을 읽거나 `server.mydata.server` 의 상수·함수를 **구현 코드에서** import 하지 마라. 이유: ADR-004·CLAUDE.md CRITICAL. 규격 상수를 직접 선언해야 "엔드포인트만 교체하면 실전환"이 코드로 증명된다. (테스트 코드에서 앱 팩토리 `create_root_app` 을 쓰는 것은 허용된다.)
- 프로필을 평문으로 저장하지 마라. 이유: ADR-010 이 AES-GCM 암호화 저장을 결정했고, 이 파일이 그 유일한 이행 지점이다.
- audit detail 에 계좌번호·거래 상대·금액을 넣지 마라. 이유: 감사 로그는 화면에 그대로 노출된다.
- LLM 을 호출하지 마라. 이유: 프로필 수신은 규격 파싱이다.
- `server/agents/**`·`server/mydata/**`·`server/run.py` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
