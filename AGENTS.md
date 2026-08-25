# AGENTS.md

codex 등 코딩 에이전트가 Baton 저장소에서 작업할 때 따르는 지침. codex는 이 파일을 작업 디렉토리에서 자동으로 읽는다.

> 이 파일은 `CLAUDE.md`(Claude Code용)의 코덱스 대응본이며 동일한 프로젝트 규칙을 담는다. **둘 중 하나를 고치면 다른 하나도 함께 갱신**하라. 전체 설계 근거는 `docs/ARCHITECTURE.md`, `docs/ADR.md` 참고.

## 프로젝트: Baton (바통) — 금융 원스톱 에이전트 허브 (2026 금융 AI Challenge, 마감 9/7 10:00)

## 기술 스택
- web/: Next.js 15, TypeScript strict mode, Tailwind CSS (배포: Vercel)
- server/: Python 3.13, FastAPI, a2a-sdk ≥1.1 (A2A 프로토콜), anthropic SDK (`claude-opus-5`) (배포: 단일 컨테이너)
- 영속화: SQLite (Work·감사 로그·위임장·암호화 프로필·레지스트리)

> 제품이 런타임에 쓰는 LLM은 Anthropic Claude(`claude-opus-5`)다. 코드를 **작성하는** 에이전트(codex)와는 별개이니 `server/agents/common/llm.py`의 anthropic SDK를 codex 관련 코드로 바꾸지 마라.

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
- CRITICAL: 새 기능 구현 시 반드시 테스트를 먼저 작성하고, 테스트가 통과하는 구현을 작성할 것 (TDD). 이는 TDD 가드 훅(아래 **Codex hooks** 참고)으로도 강제되지만, 가드는 가드레일일 뿐이니 **규칙을 스스로 지켜라**.
- 각 작업은 `npm run lint && npm run test`와 `.venv/bin/python -m pytest -q`가 통과한 상태(green)로 끝내라.
- 위험한 명령(`rm -rf`, `git push --force`, `git reset --hard`, `DROP TABLE` 등)은 실행하지 마라.
- 커밋 메시지는 conventional commits 형식 (feat:, fix:, docs:, refactor:)
- 오픈소스 의존성은 라이선스를 README에 명시 (공모전 표절 규정 대응)

## 명령어
```
cd web && npm run dev                     # 프론트 개발 서버 (:3000)
cd web && npm run build                   # 프론트 프로덕션 빌드
npm run lint                              # ESLint (루트 → web 프록시)
npm run test                              # 프론트 테스트 (루트 → web 프록시)
.venv/bin/python -m pytest -q             # 백엔드 + 하네스 테스트 (루트에서 실행, live 제외)
.venv/bin/python -m pytest -m live -q -s  # 실 Anthropic 호출 (유료) — 명시할 때만 실행
.venv/bin/python server/run.py            # 서버 일괄 기동 (:8000)
```

배포 후 점검은 `.venv/bin/python scripts/verify_deploy.py <api_base> --origin <web_origin>` — 상세는 `docs/DEPLOY.md`.

의존성이 없는 새 워크트리라면 먼저 아래를 실행하라 — 안 하면 검증 게이트가 계속 실패한다.

```
uv venv .venv --python 3.13 && uv pip install --python .venv/bin/python -e "server[dev]"
npm --prefix web install
```

## 하네스 (scripts/)
`scripts/execute.py`는 phase 디렉토리의 step을 순차 실행하는 자가-교정 하네스다. step마다 **독립 세션**을 열어 구현을 위임한다(이전 step의 대화 기억은 없다). 기본은 codex:

```
codex exec --json --dangerously-bypass-approvals-and-sandbox --dangerously-bypass-hook-trust <prompt>
```

- `python3 scripts/execute.py <phase-dir> [--push]` 로 실행한다.
- `--dangerously-bypass-approvals-and-sandbox`는 승인 프롬프트·샌드박스를 건너뛴다(자동화 전용). 외부에서 통제된 환경에서만 사용하라.
- `--dangerously-bypass-hook-trust`는 훅 신뢰 확인을 건너뛴다. **이 플래그가 없으면 미신뢰 상태에서 아래 가드가 조용히 skip 된다.**
- 프롬프트에는 이 파일(AGENTS.md, 없으면 CLAUDE.md 폴백)과 `docs/*.md`가 가드레일로 주입되고, 완료된 step의 `summary`가 컨텍스트로 누적된다.
- step별 산출물은 `phases/<dir>/step{N}-output.json`, 진행 상태는 `index.json`에 기록된다.
- 하네스 스크립트 자체를 수정할 때는 `.venv/bin/python -m pytest scripts/test_execute.py`를 green으로 유지하라.

### 사용량 한도 폴백
codex가 **사용량 한도**로 죽으면 그 step만 `claude -p`로 넘긴다(`_invoke_agent`). 평범한 실패는 폴백하지 않는다 — 그건 기존 3회 재시도가 처리해야 한다. 어느 에이전트가 돌았는지는 `step{N}-output.json`의 `agent` 필드에 남는다.

폴백된 세션은 codex 훅이 아니라 `.claude/settings.json`의 훅을 적용받는다. 두 설정이 같은 가드(위험명령·TDD·검증)를 걸고 있어야 하는 이유다.

codex·claude가 **둘 다** 한도면 재시도 없이 `blocked`로 중단한다(exit 2). 한도가 리셋된 뒤 해당 step의 `status`를 `pending`으로 되돌리고 `blocked_reason`을 지운 다음 재실행하면, 완료된 step은 건너뛰고 죽은 지점부터 이어간다.

## Codex hooks
가드 로직은 저장소 안(`scripts/hooks/codex-*.sh`)에 있지만, **등록은 전역 `~/.codex/hooks.json`에 한다.**

- `PreToolUse` → `scripts/hooks/codex-block-dangerous.sh`: `rm -rf`·`git push --force`·`git reset --hard`·`DROP TABLE` 차단.
- `PreToolUse` → `scripts/hooks/codex-tdd-guard.sh`: apply_patch 패치에서 대상 파일을 추출해 공유 `tdd-guard.sh`에 위임(테스트 없는 구현 코드 차단).
- `Stop` → `scripts/hooks/codex-verify-gate.sh`: 공유 `verify.sh`를 돌려 실패 시 `decision:block`으로 codex를 이어 자가교정(통과 시 정상 종료). `stop_hook_active`로 1회만 이어진다.

### 설치
```
bash scripts/install-codex-hooks.sh
```
멱등하다. **codex를 업데이트하거나 Orca가 `~/.codex/hooks.json`을 덮어쓰면 다시 실행하라.** 등록이 저장소 밖 머신 로컬 상태라, 새 머신·새 사용자는 클론 후 이걸 한 번 돌려야 가드가 걸린다. 대화형 codex는 추가로 `/hooks`에서 한 번 trust 해야 하고, `codex exec`는 `--dangerously-bypass-hook-trust`로 우회한다.

### 왜 전역인가 (codex 0.149 실측)
**codex는 프로젝트 레이어의 훅 등록을 지원하지 않는다.** `.codex/hooks.json`도, `.codex/config.toml`의 `[hooks]` 테이블도 무시된다. 같은 `config.toml`의 다른 키(`model_reasoning_effort`)는 정상 반영되므로 파싱 문제가 아니라 훅 한정이다. 저장소에 `.codex/`를 두는 방식은 **조용히 아무것도 하지 않으니** 되살리지 마라.

전역에 등록되는 명령은 디스패처다 — 매 호출마다 현재 git 저장소 루트를 구해 거기에 해당 스크립트가 있을 때만 실행하고, 없으면 통과한다. 그래서 경로 하드코딩이 없고, 무관한 저장소에는 영향이 없으며, 이 저장소의 어느 워크트리에서든 동작한다.

CRITICAL: **`matcher`로 툴 이름을 거르지 마라.** codex의 셸 툴 이름은 버전·기능 플래그에 따라 `shell`·`shell_command`·`unified_exec`로 갈리고 Claude Code의 `"Bash"`·`"Edit|Write"`와는 매치되지 않는다. 이름으로 걸면 가드가 등록만 되고 실제로는 안 걸린다. 세 스크립트 모두 대상이 아니면 스스로 통과하도록 작성돼 있다.
