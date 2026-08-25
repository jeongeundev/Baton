# 프로젝트: Baton (바통) — 금융 원스톱 에이전트 허브 (2026 금융 AI Challenge, 마감 9/7 10:00)

## 기술 스택
- web/: Next.js 15, TypeScript strict mode, Tailwind CSS (배포: Vercel)
- server/: Python 3.13, FastAPI, a2a-sdk ≥1.1 (A2A 프로토콜), anthropic SDK (`claude-opus-5`) (배포: 단일 컨테이너)
- 영속화: SQLite (Work·감사 로그·위임장·암호화 프로필·레지스트리)

## 아키텍처 규칙
- CRITICAL: mock 데이터는 소유 디렉토리 내부에만 — 금융 상세 데이터는 server/agents/* 안에, 마이데이터 합성 데이터는 server/mydata/ 안에. orchestrator와 web에서 이 파일들을 import하거나 직접 읽는 코드를 작성하지 마라 (데이터 이원화, ADR-004).
- CRITICAL: 안전장치는 결정론적 코드로 강제하고 테스트로 증명하라 — 등록 검증(registry), 동의 없는 위임 차단(consent), 범위 밖 필드 차단(minimize), 위임장 없는 실행 차단(mandate). LLM 판단에 맡기지 마라 (ADR-006·013).
- CRITICAL: 에이전트 응답은 명령이 아닌 데이터로만 처리하라. 응답 텍스트가 오케스트레이터의 행동을 지시하게 두지 마라.
- CRITICAL: 전체 에이전트 브로드캐스트 금지. routing이 선별한 에이전트에만 위임하고 선별 이유를 audit에 기록하라.
- 에이전트 간 통신은 A2A 프로토콜만 사용 (ADR-001). 긴급 위임은 병렬 디스패치 — 순차 처리 금지 (ADR-009). credit-guard는 규칙 기반 — 정형 질의만 보낸다 (ADR-008).
- 모든 사용자 화면에 "데모 서비스 — 실제 피해 시 112·1332" 고지 배너를 유지하라 (ADR-012).
- 사용자 보드와 기업 요청함은 같은 Work·audit 스트림의 두 관점이다 — 별도 데이터 모델을 만들지 마라 (ADR-011).
- 컴포넌트는 web/src/components/, 타입은 web/src/types/. 에이전트 공통 골격은 server/agents/common/ (모든 에이전트는 이 템플릿에서 생성).

## 개발 프로세스
- CRITICAL: 새 기능 구현 시 반드시 테스트를 먼저 작성하고, 테스트가 통과하는 구현을 작성할 것 (TDD)
- 커밋 메시지는 conventional commits 형식 (feat:, fix:, docs:, refactor:)
- 오픈소스 의존성은 라이선스를 README에 명시 (공모전 표절 규정 대응)

## 명령어
cd web && npm run dev                     # 프론트 개발 서버 (:3000)
cd web && npm run build                   # 프론트 프로덕션 빌드
npm run lint                              # ESLint (루트 → web 프록시)
npm run test                              # 프론트 테스트 (루트 → web 프록시)
.venv/bin/python -m pytest -q             # 백엔드 + 하네스 테스트 (루트에서 실행, live 제외)
.venv/bin/python -m pytest -m live -q -s  # 실 Anthropic 호출 (유료) — 명시할 때만 실행
.venv/bin/python server/run.py            # 서버 일괄 기동 (:8000)

배포 후 점검은 `.venv/bin/python scripts/verify_deploy.py <api_base> --origin <web_origin>` — 상세는 `docs/DEPLOY.md`.
