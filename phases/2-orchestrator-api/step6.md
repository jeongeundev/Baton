# Step 6: events-sse

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — 「단일 이벤트 스트림」 원칙
- `/docs/adr/README.md` — **ADR-005**(감사 로그 SQLite + SSE), ADR-011
- `/docs/PRD.md` — 「핵심 기능」 7(감사 로그), 심사자 여정 4번(활동 패널)
- `server/orchestrator/audit.py` — `list_events(session_id, since_id, limit)` 와 `AuditEvent`
- `server/orchestrator/db.py` — `idx_audit_events_session` 인덱스는 이 커서 조회를 위해 만들어졌다
- `server/orchestrator/main.py` — 직전 step 들이 만든 API. 반드시 현재 내용을 읽어라
- `server/tests/test_audit.py`, `server/tests/test_flow_api.py`

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

### 이벤트 스트림 엔드포인트

`text/event-stream` 으로 그 세션의 감사 이벤트를 실시간 전달한다.

- **커서 기반**: `since_id` 를 쿼리 파라미터로 받고, 표준 재연결 헤더 `Last-Event-ID` 도 지원한다.
  각 이벤트의 SSE `id:` 는 감사 이벤트의 정수 id 다 — 재연결이 정확히 이어진다
- **폴링 간격**: `audit.list_events(since_id=...)` 를 짧은 간격으로 다시 읽는다. 간격은 상수로 두고
  근거를 주석에 적어라. 단일 프로세스 + SQLite 이므로 pub/sub 을 만들지 마라 (ADR-005 의 "의존성
  없이 실시간을 해결하는 최소 구성")
- **하트비트**: 이벤트가 없어도 주기적으로 주석 라인(`: ...`)을 보내 프록시·로드밸런서가 유휴 연결을
  끊지 못하게 한다. 배포 환경(컨테이너 + Vercel)에서 이것이 없으면 활동 패널이 조용히 죽는다
- **연결 종료 감지**: 클라이언트가 끊으면 루프를 끝낸다. 끊긴 연결에 계속 쓰면 태스크가 남는다
- **세션 격리**: 다른 세션의 이벤트는 절대 나가지 않는다
- 프록시 버퍼링 방지 헤더(`Cache-Control: no-cache`, `X-Accel-Buffering: no`)를 붙여라

### 이벤트 페이로드

`AuditEvent` 를 그대로 직렬화하되, **값 없는 사실만 담는 기존 원칙을 유지한다** — 감사 이벤트의
`detail` 은 이미 그 규칙으로 기록돼 있다. 스트림에서 새로 값을 붙이지 마라.

SSE `event:` 필드에 감사 이벤트 type 을 실어 프론트가 타입별로 처리할 수 있게 하라.

### 테스트 (TDD — 먼저 작성한다)

`server/tests/test_events_sse.py`(신규). `httpx` 의 스트리밍 요청으로 앱을 직접 호출한다.
테스트가 무한 대기에 빠지지 않도록 **반드시 타임아웃과 종료 조건을 두어라**.

- 이미 쌓인 이벤트가 `since_id` 이후만 나온다
- 스트림을 연 뒤 발생한 이벤트가 도착한다
- 각 이벤트에 `id:` 가 있고 그 값이 감사 이벤트 id 와 같다
- 다른 세션의 이벤트는 나오지 않는다
- 이벤트가 없을 때 하트비트가 나간다
- 클라이언트가 끊으면 서버 루프가 끝난다 (남은 태스크가 없음을 증명하라)

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

테스트 전체 실행 시간이 눈에 띄게 늘어나면 폴링 간격·대기 조건을 다시 보라 — 스트림 테스트가
고정 `sleep` 으로 시간을 태우고 있을 가능성이 높다.

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가? (별도 메시지 브로커·의존성 추가 금지)
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가?
3. 결과에 따라 `phases/2-orchestrator-api/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

`summary` 에는 스트림 엔드포인트 경로, 커서 파라미터 이름, 폴링 간격, 이벤트 형식(id/event/data)을
담아라 — web(task 3·4)이 이 형식으로 구독한다.

## 금지사항

- 메시지 브로커·pub-sub 라이브러리·별도 프로세스를 도입하지 마라. 이유: ADR-005 는 "의존성 없이
  영속 기록과 실시간 시각화를 동시에 해결하는 최소 구성"을 선택했다.
- 스트림에서 감사 로그에 없는 값을 새로 만들어 내보내지 마라. 이유: 화면에 보이는 것은 기록된 사실과
  같아야 한다. 스트림이 사실의 두 번째 출처가 되면 감사 로그의 의미가 사라진다.
- 종료 조건 없는 루프를 만들지 마라. 이유: 끊긴 연결에 계속 쓰는 태스크가 쌓이면 심사 기간 상시 가동이
  깨진다.
- 웹소켓으로 바꾸지 마라. 이유: ARCHITECTURE.md 와 ADR-005 가 SSE 를 명시한다. 단방향 스트림에
  양방향 프로토콜은 불필요한 복잡성이다.
- 기존 테스트를 깨뜨리지 마라.
