# 배포 절차

마감 직전에 처음 읽어도 그대로 실행할 수 있도록 적은 Baton 배포 체크리스트다. 실제 플랫폼 계정,
도메인, 과금 티어는 배포 담당자가 선택한다.

## 1. 배포 형태

Baton은 [ADR-007](ADR.md)의 결정대로 서버 컨테이너 1개와 Vercel의 `web` 1개로 배포한다.
서버 컨테이너에는 orchestrator, 모의 마이데이터 서버, 에이전트 4종이 함께 뜨지만 에이전트 간
통신은 실제 HTTP A2A를 사용한다. 저장소는 Railway나 Render 전용 설정이 아니라 루트
[`Dockerfile`](../Dockerfile) 하나만 제공하며, 플랫폼은 배포 시점에 고른다.

서버 플랫폼은 다음 두 조건을 모두 만족해야 한다.

- 심사 기간에 sleep/cold start가 없는 티어
- SQLite 파일을 재배포 뒤에도 보존할 영속 볼륨 지원

## 2. 환경변수

| 이름 | 로컬 | 배포 | 예시 값 | 누락 시 증상 |
|---|---|---|---|---|
| `ANTHROPIC_API_KEY` | LLM 여정에 필수 | 필수 | `sk-ant-...` | 서버는 기동되지만 brain 질의와 LLM 기반 에이전트 실행이 호출 시점에 실패한다. |
| `BATON_BASE_URL` | 선택 | 필수 | `https://api.example.com` | 기본값 `http://localhost:8000`으로 Agent Card와 허용 호스트가 조립되어, 배포 도메인에서 에이전트 카드 검증·호출이 실패한다. |
| `BATON_WEB_ORIGINS` | 선택 | 필수 | `https://baton.vercel.app` | 기본값 `http://localhost:3000`만 CORS 허용되어 배포된 web의 API 요청이 브라우저에서 차단된다. 복수 값은 쉼표로 구분한다. |
| `BATON_DB_PATH` | 선택 | 영속화 시 필수 | `/data/baton.db` | 기본값 `server/data/baton.db`를 쓴다. 비영속 파일시스템이면 재배포 때 SQLite 데이터가 사라진다. |
| `BATON_ENCRYPTION_KEY` | 선택 | 필수 | 아래 생성 명령의 출력 | 없으면 프로세스 수명 동안만 쓰는 임시 AES 키를 만든다. 재기동 후 기존 프로필 복호화가 실패한다. |
| `BATON_MANDATE_SECRET` | 선택 | 필수 | 아래 생성 명령의 출력 | 없으면 프로세스 수명 동안만 쓰는 임시 HMAC 시크릿을 만든다. 재기동 후 기존 위임장 검증이 `bad_signature`로 실패한다. |
| `PORT` | 선택 | 플랫폼이 지정하면 필수 | `8000` | 기본값 `8000`으로 listen한다. 플랫폼이 다른 포트를 기대하면 헬스 체크와 트래픽 연결이 실패한다. |
| `NEXT_PUBLIC_API_BASE` | 로컬 web은 선택 | Vercel 빌드에 필수 | `https://api.example.com` | 기본값 `http://localhost:8000`이 브라우저 번들에 들어가 배포된 web이 사용자의 localhost를 호출한다. |

로컬 기본값은 [`.env.example`](../.env.example)과 일치한다. 실제 키나 시크릿은 저장소에 커밋하지
않고 서버 플랫폼의 시크릿 환경변수로 저장한다.

## 3. 시크릿 생성

`BATON_ENCRYPTION_KEY`는 서버가 기대하는 base64 인코딩 32바이트 키다.

```bash
python3 -c 'import base64, secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())'
```

`BATON_MANDATE_SECRET`은 HMAC-SHA256에 사용할 고정 문자열이다.

```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'
```

각 출력값을 한 번만 생성해 안전한 곳에 보관하고, 서버의 해당 환경변수에 그대로 넣는다.

## 4. 배포 순서

서버와 web의 도메인이 서로의 설정에 필요하므로 아래 순서를 지킨다.

1. 루트 [`Dockerfile`](../Dockerfile)로 서버 컨테이너를 먼저 배포해 서버 도메인을 확정한다.
2. 확정된 서버 도메인을 `BATON_BASE_URL`에 넣고 서버를 재시작한다. Agent Card의 절대 A2A URL이 이 값으로 조립된다.
3. Vercel에 web을 배포한다. Root Directory는 `web`, 환경변수는 `NEXT_PUBLIC_API_BASE=<서버 도메인>`으로 설정한다.
4. 확정된 Vercel 도메인을 서버의 `BATON_WEB_ORIGINS`에 넣고 서버를 다시 시작한다.

`NEXT_PUBLIC_*` 환경변수는 Next.js 빌드 시 브라우저 번들에 인라인된다. Vercel에서
`NEXT_PUBLIC_API_BASE` 값을 바꾼 뒤에는 환경변수 저장만으로 끝내지 말고 반드시 web을 재배포해야
새 값이 반영된다.

## 5. 데이터 영속

SQLite 데이터는 `BATON_DB_PATH`가 가리키는 파일 하나에 저장된다. 서버 플랫폼의 영속 볼륨을
붙이고, 예를 들어 볼륨 마운트가 `/data`라면 `BATON_DB_PATH=/data/baton.db`로 설정한다.

- 볼륨 사용: 재배포·컨테이너 교체 뒤에도 세션, Work, 감사 로그, 암호화 프로필, 등록 에이전트,
  동의와 위임장이 남는다.
- 볼륨 미사용: 플랫폼의 임시 파일시스템이 초기화될 때 위 데이터가 모두 사라진다. 데모를 처음부터
  다시 시작해야 하며 기업 모드에서 등록한 에이전트도 다시 등록해야 한다.

볼륨 없이 운영하더라도 `BATON_ENCRYPTION_KEY`와 `BATON_MANDATE_SECRET`은 반드시 고정한다.
임시 키는 단순히 데이터를 초기화하는 것이 아니라, 같은 파일이 남은 재기동 상황에서도 기존
프로필을 복호화하지 못하고 기존 위임장 서명을 검증하지 못하게 한다. 볼륨과 두 시크릿 중 하나만
고정해서는 기존 상태를 온전히 이어갈 수 없다.

## 6. 배포 후 점검

저장소 루트에서 서버 도메인과 Vercel 도메인을 넣어 실행한다.

```bash
.venv/bin/python scripts/verify_deploy.py https://api.example.com --origin https://baton.vercel.app
```

모든 항목이 `PASS`여야 한다. 실패 항목은 다음 설정을 우선 확인한다.

| FAIL | 우선 확인할 항목 |
|---|---|
| `network` | 서버 도메인, 컨테이너 기동, `PORT`, 플랫폼 네트워크·헬스 체크 |
| `health` | 서버 컨테이너가 루트 [`Dockerfile`](../Dockerfile)로 정상 기동했는지, 모든 서브앱이 포함됐는지 |
| `meta` | 서버 도메인과 orchestrator 라우팅 상태 |
| `agent-cards` | `BATON_BASE_URL`이 점검에 넣은 서버 도메인과 정확히 같은지 |
| `cors-preflight`, `cors-request` | `BATON_WEB_ORIGINS`에 점검의 Vercel origin이 정확히 포함됐는지 |
| `sse` | SSE를 프록시가 버퍼링하는지, 연결이 타임아웃 전에 첫 이벤트를 전달하는지 |

점검 스크립트의 세션 생성은 LLM을 호출하지 않으므로 `ANTHROPIC_API_KEY`의 유효성·잔액은 별도로
실제 심사 여정으로 확인한다.

## 7. 심사 기간 운영 체크리스트

- [ ] sleep/cold start가 없는 서버 티어를 유지한다.
- [ ] 서버 `/health`가 `200`과 모든 mount를 반환하는지 매일 확인한다.
- [ ] Anthropic API 키가 유효하고 심사 기간에 쓸 잔액·한도가 남아 있는지 확인한다.
- [ ] 세션당 LLM 호출 한도는 [`session.LLM_CALL_LIMIT`](../server/orchestrator/session.py) 기준 **8회**다. 반복 시연은 새 세션으로 시작한다.
- [ ] 서버 영속 볼륨과 `BATON_DB_PATH`, 고정 암호화 키·위임장 시크릿을 확인한다.
- [ ] 서버와 Vercel 도메인으로 위 배포 후 점검을 다시 실행한다.
- [ ] 접수 마감 **2026-09-07 10:00** 이후에는 산출물을 수정할 수 없으므로, 마감 전에 최종 URL과 전체 심사 여정을 확정한다.

## 8. 성능 기준

실 Anthropic 기준 로컬 smoke 측정치는 다음과 같다. 이는 SLA가 아니라 심사자가 각 단계에서 기다릴
시간을 판단하는 배포 후 기준선이다.

| 단계 | 측정 시간 |
|---|---:|
| 진단 (규칙 기반, LLM 미호출) | 0.00초 |
| 기관 디스패치 | 22.61초 |
| brain 질의 | 18.98초 |
| 대응 플랜 종합 | 17.62초 |
| 전체 여정 | 59.26초 |

진단은 [`diagnosis.py`](../server/orchestrator/diagnosis.py)가 규칙 기반·결정론적이라 모델을 타지 않는다 —
이 단계가 느려지면 원인은 LLM 이 아니라 서버 리소스나 DB 다. 실 LLM 구간은 기관 디스패치·brain 질의·대응 플랜 셋이다.

배포 후 각 단계가 이 기준보다 현저히 느리면 sleep/cold start, 서버 리소스, 외부 네트워크,
Anthropic API 상태를 점검한다. 기준값의 원본은 [`phases/5-deploy/index.json`](../phases/5-deploy/index.json)의
step 0 summary다.
