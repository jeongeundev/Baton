# Step 3: deploy-guide

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — "시스템 구성 (배포 형태 그대로)"
- `/docs/adr/README.md` — ADR-007(배포), ADR-001(A2A 는 실제 HTTP), ADR-005(SQLite + SSE), ADR-006(위임장 서명)
- `/docs/PRD.md` — "심사 제약" 절 (웹서비스 URL 상시 확인 가능, sleep/cold start 금지, 세션당 LLM 호출 제한)
- `README.md` — 문서 링크 목록과 로컬 실행 절차
- `.env.example` — step 1 에서 갱신된 환경변수 목록
- `server/orchestrator/db.py`(`BATON_DB_PATH`), `profile.py`(`BATON_ENCRYPTION_KEY`), `mandate.py`(`BATON_MANDATE_SECRET`), `session.py`(`LLM_CALL_LIMIT`)
- 이전 step 산출물: 루트 `Dockerfile`, `.dockerignore`, `scripts/verify_deploy.py`, `phases/5-deploy/index.json` 의 step 0~2 summary

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

### `docs/DEPLOY.md` 신규 작성

마감 직전에 처음 읽어도 그대로 따라 할 수 있는 배포 절차서다. 아래를 반드시 포함한다.

**1. 배포 형태** — 서버 컨테이너 1개 + web(Vercel). ADR-007 이 Railway/Render 를 예시로 들었으나
이 저장소는 **범용 Dockerfile 하나**만 제공하며 플랫폼은 배포 시점에 고른다는 현재 상태를 적어라.
플랫폼 선택 기준은 PRD 심사 제약에서 온다: sleep/cold start 없는 티어, 영속 볼륨 지원.

**2. 환경변수 표** — 이름 / 필수 여부(로컬·배포 구분) / 예시 값 / **누락 시 증상**. 최소한
`ANTHROPIC_API_KEY`, `BATON_BASE_URL`, `BATON_WEB_ORIGINS`, `BATON_DB_PATH`,
`BATON_ENCRYPTION_KEY`, `BATON_MANDATE_SECRET`, `PORT`, `NEXT_PUBLIC_API_BASE` 를 담는다.
"누락 시 증상"은 추측하지 말고 코드에서 확인해 적어라 (예: 서명 키 미설정 → 재기동 시 기존 위임장
검증 실패).

**3. 시크릿 생성** — `BATON_ENCRYPTION_KEY`(base64 32바이트)와 `BATON_MANDATE_SECRET` 을 만드는
커맨드를 그대로 복사해 쓸 수 있게 적어라. 형식은 `server/orchestrator/profile.py` 와 `mandate.py`
가 기대하는 것과 일치해야 한다 — 코드를 읽고 확인하라.

**4. 배포 순서** — 여기에 순환 의존이 있다. 순서를 틀리면 화면이 죽는다:

1. 서버 컨테이너를 먼저 배포해 **도메인을 확정**한다
2. 확정된 도메인을 `BATON_BASE_URL` 로 주입하고 재시작한다 (에이전트 카드의 절대 URL 이 여기서 조립된다 — ADR-001)
3. web 을 Vercel 에 배포한다. Root Directory 는 `web`, 환경변수는 `NEXT_PUBLIC_API_BASE=<서버 도메인>`
4. 확정된 Vercel 도메인을 `BATON_WEB_ORIGINS` 에 넣고 서버를 다시 시작한다

`NEXT_PUBLIC_*` 는 **빌드 시점에 번들로 인라인**된다. Vercel 에서 값을 바꾸면 반드시 재배포해야
반영된다 — 이 사실을 명시하라 (환경변수만 바꾸고 왜 안 되는지 헤매는 것이 가장 흔한 사고다).

**5. 데이터 영속** — SQLite 는 `BATON_DB_PATH` 가 가리키는 파일 하나다(ADR-005). 볼륨을 붙이지
않으면 재배포 때 Work·감사 로그·등록 에이전트가 사라진다. 볼륨을 붙일 때와 붙이지 않을 때 각각
무엇을 잃는지 적고, **볼륨 없이 가더라도 `BATON_ENCRYPTION_KEY` 와 `BATON_MANDATE_SECRET` 은
반드시 고정하라**는 점을 강조하라 (임시 키는 재기동 시 기존 데이터를 해독 불가로 만든다).

**6. 배포 후 점검** — `python scripts/verify_deploy.py <서버도메인> --origin <vercel도메인>` 을
실행하는 절차. 각 FAIL 항목이 어떤 환경변수를 가리키는지 요약한다.

**7. 심사 기간 운영 체크리스트** — PRD 심사 제약에서 파생한다: 상시 가동(sleep 없는 티어),
`/health` 확인, Anthropic API 키 잔액, 세션당 LLM 호출 제한(`session.LLM_CALL_LIMIT` 의 실제 값을
코드에서 확인해 적어라), 마감 후 산출물 수정 불가.

**8. 성능 기준** — step 0 의 실 LLM 측정치(진단·디스패치·brain 소요시간)를 `phases/5-deploy/index.json`
의 step 0 summary 에서 가져와 "심사자가 각 단계에서 기다리는 시간"으로 적어라. 배포 후 이보다
현저히 느리면 무언가 잘못된 것이라는 기준선이 된다.

### `README.md` 에 링크 추가

"문서" 목록에 `docs/DEPLOY.md` 를 추가한다. README 의 기존 구조·문체를 그대로 따르고 그 외에는
손대지 마라.

## Acceptance Criteria

```bash
# 1. 문서에 적은 시크릿 생성 커맨드가 실제로 동작하는지 — 문서에서 그대로 복사해 실행한다
#    (생성된 값으로 서버가 기동되고 위임장·프로필이 동작하는지까지 확인)

# 2. 문서의 배포 순서를 로컬에서 리허설한다
docker build -t baton-server .
docker run -d --name baton-guide -p 18000:8000 \
  -e BATON_BASE_URL=http://localhost:18000 \
  -e BATON_WEB_ORIGINS=http://localhost:3000 \
  -e BATON_ENCRYPTION_KEY=<문서 커맨드로 생성한 값> \
  -e BATON_MANDATE_SECRET=<문서 커맨드로 생성한 값> \
  baton-server
.venv/bin/python scripts/verify_deploy.py http://localhost:18000 --origin http://localhost:3000
docker rm -f baton-guide

# 3. 문서 안의 저장소 내부 링크가 전부 존재하는 파일을 가리키는지 확인

# 4. 기존 검증
.venv/bin/python -m pytest -q
npm run lint && npm run test
```

## 검증 절차

1. 위 AC 커맨드를 실행한다. **문서에 적은 커맨드를 문서에서 복사해 실행하라** — 눈으로 읽고 다시
   타이핑하면 문서의 오타가 걸러지지 않는다.
2. 환경변수 표의 "누락 시 증상"이 실제 코드 동작과 일치하는지 대조한다. 추측으로 적힌 항목이
   있으면 코드를 읽어 고쳐라.
3. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 의 배포 형태와 DEPLOY.md 의 서술이 어긋나지 않는가?
   - ADR 기술 스택을 벗어난 도구(k8s, nginx, 별도 리버스 프록시 등)를 끌어들이지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
4. 결과에 따라 `phases/5-deploy/index.json` 의 step 3 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary"` 에 문서 경로와 담긴 절차를 한 줄로 요약한다
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message"` 기록
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason"` 기록 후 즉시 중단

## 금지사항

- 실제 배포를 시도하지 마라 (Railway/Render/Vercel CLI 로그인, `vercel deploy`, 플랫폼 API 호출 금지). 이유: 계정 인증과 과금은 사용자의 결정이다. 이 step 의 산출물은 사용자가 따라 할 절차서다.
- `docs/adr/README.md` 를 수정하지 마라. 이유: ADR-007 의 문구 조정은 서류 작성 task 의 범위다. 플랫폼 미정이라는 현재 상태는 DEPLOY.md 안에 적으면 된다.
- 실제 API 키·시크릿 값을 문서에 적지 마라. 생성 커맨드와 자리표시자만 적어라. 이유: 문서는 커밋되고 공모전 제출물에 포함될 수 있다.
- 플랫폼 종속 설정 파일을 이 step 에서 새로 만들지 마라. 이유: step 1 의 결정("범용 Dockerfile 하나")을 뒤집는 것이다.
- README 의 기존 내용(로컬 실행 절차, 오픈소스 라이선스 표)을 고치지 마라. 이유: 라이선스 표는 공모전 표절 규정 대응 산출물이고, 이 step 의 범위는 링크 한 줄 추가다.
- 문서에 검증하지 않은 커맨드를 적지 마라. 이유: 마감 직전에 따라 하는 사람은 커맨드가 틀렸는지 판단할 여유가 없다.
- 기존 테스트를 깨뜨리지 마라.
