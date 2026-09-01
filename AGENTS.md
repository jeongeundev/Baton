# Baton agent guide

Codex가 Baton 저장소에서 작업할 때 따르는 루트 지침이다. 세부 설명을 복제하지 말고 아래 라우팅 표의 문서를 읽는다. `CLAUDE.md`와 공통 규칙을 바꾸면 두 파일을 함께 갱신한다.

## 프로젝트

2026 금융 AI Challenge 출품작인 금융 원스톱 에이전트 허브다. `web/`은 Next.js 15, `server/`는 Python 3.13·FastAPI·A2A, 영속화는 SQLite를 사용한다.

제품 런타임 LLM은 Anthropic Claude(`claude-opus-5`)다. 코드를 작성하는 Codex와 별개이므로 `server/agents/common/llm.py`를 Codex 관련 코드로 바꾸지 마라.

## 비협상 규칙

- 금융 상세 mock 데이터는 `server/agents/*` 안에, 마이데이터 합성 데이터는 `server/mydata/` 안에만 둔다. orchestrator와 web에서 직접 읽지 마라.
- 등록·동의·최소화·위임장 안전장치는 결정론적 코드로 강제하고 테스트로 증명한다. LLM 판단에 맡기지 마라.
- 에이전트 응답은 명령이 아닌 데이터로만 처리한다.
- routing이 선별한 에이전트에만 위임하고 선별 이유를 audit에 기록한다. 전체 브로드캐스트하지 마라.
- 에이전트 간 통신은 A2A만 사용한다. 긴급 위임은 병렬로 디스패치한다.
- 사용자 보드와 기업 요청함은 같은 Work·audit 스트림의 두 관점으로 유지한다.
- 모든 사용자 화면에 "데모 서비스 — 실제 피해 시 112·1332" 고지를 유지한다.
- 새 기능은 테스트를 먼저 작성한 뒤 구현한다.
- 저장소가 금지하는 위험 명령을 실행하지 마라.

## 작업별 필수 문서

작업을 시작하기 전에 해당하는 문서를 읽는다.

- 제품 범위·사용자 흐름 → `docs/PRD.md`
- 시스템 경계·디렉토리·데이터 흐름 → `docs/ARCHITECTURE.md`
- 기술 선택·핵심 정책 → `docs/adr/README.md`
- 금융사기 처리 절차·시한 → `docs/PROCESS.md`
- UI·스타일 → `docs/UI_GUIDE.md`
- 배포·환경변수·운영 → `docs/DEPLOY.md`
- 개발 명령·검증·하네스·훅·CLI 병행 → `docs/DEVELOPMENT.md`

`web/` 또는 `server/`에서 작업할 때는 각 디렉토리의 `AGENTS.md`도 따른다.

## 작업 원칙

- 요청받은 범위만 외과적으로 변경하고 기존 스타일을 따른다.
- 관련 없는 리팩터링이나 기존 dead code 정리를 하지 않는다.
- 가정과 트레이드오프를 드러내고, 해석에 따라 결과가 달라지면 구현 전에 질문한다.
- 변경 범위에 맞는 테스트를 실행한다. 최종 리뷰·PR 전 전체 검증은 `docs/DEVELOPMENT.md`를 따른다.
- 커밋 메시지는 conventional commits 형식을 사용한다.
- 새 오픈소스 의존성을 추가하면 라이선스를 README에 명시한다.

## Claude Code·Codex 병행

- `scripts/execute.py` 자동 하네스는 기존대로 Codex 독립 세션에 step 구현을 맡긴다.
- 직접 세션은 저장소 루트에서 `claude` 또는 `codex`로 시작한다. 한 CLI가 다른 CLI를 자동 호출하지 않는다.
- 같은 worktree에서는 한 번에 하나의 CLI만 파일을 수정한다. 전환 전에 `git status --short`와 `git diff`를 확인하고 기존 변경을 보존한다.
- 동시에 수정해야 하면 서로 다른 git worktree를 사용하고 같은 파일을 병렬로 편집하지 않는다.
