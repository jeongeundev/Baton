# 개발 가이드

Baton의 로컬 개발, 검증, Claude Code·Codex 병행, 자동 하네스와 훅 운영 절차를 다룬다. 제품 구조는 `ARCHITECTURE.md`, 기술 결정 근거는 `ADR.md`를 참고한다.

## 로컬 개발

```bash
cd web && npm run dev
cd web && npm run build
npm run lint
npm run test
.venv/bin/python -m pytest -q
.venv/bin/python server/run.py
```

`live` 테스트는 실제 Anthropic 호출 비용이 발생하므로 사용자가 명시했을 때만 실행한다.

```bash
.venv/bin/python -m pytest -m live -q -s
```

의존성이 없는 새 worktree에서는 먼저 설치한다.

```bash
uv venv .venv --python 3.13
uv pip install --python .venv/bin/python -e "server[dev]"
npm --prefix web install
```

## 검증 기준

구현 중에는 변경 범위에 맞는 테스트를 실행한다. 작업 완료·코드 리뷰·PR 전에는 전체 검증을 실행한다.

```bash
npm run lint
npm run test
npm --prefix web run build
.venv/bin/python -m pytest -q
```

배포 후 점검은 `DEPLOY.md`를 따른다.

```bash
.venv/bin/python scripts/verify_deploy.py <api_base> --origin <web_origin>
```

## Claude Code·Codex 직접 병행

- 요구사항 탐색·설계 논의·하네스 step 작성처럼 대화 맥락이 긴 작업은 Claude Code를 우선 사용한다.
- 범위가 정해진 구현·테스트·버그 수정과 독립 리뷰는 Codex를 우선 사용한다.
- 이는 기본 역할일 뿐이며 사용자가 어느 CLI에든 다른 역할을 지시할 수 있다.
- 직접 세션은 저장소 루트에서 `claude` 또는 `codex`로 시작한다. 비대화형 Codex 리뷰는 `codex review`를 사용한다.
- CLI를 전환할 때 미완료 변경을 다음 세션에 알리고 기존 변경을 보존하도록 지시한다.

## 자동 하네스

`scripts/execute.py`는 phase의 step을 순차 실행하는 자가 교정 하네스다. step마다 이전 대화 기억이 없는 독립 세션을 열며 기본 구현 에이전트는 Codex다.

```bash
python3 scripts/execute.py <phase-dir>
python3 scripts/execute.py <phase-dir> --push
```

하네스는 다음을 처리한다.

- `feat-<phase>` 브랜치 생성 및 전환
- 루트 지침과 `docs/*.md`를 step 프롬프트에 주입
- 완료된 step의 `summary`를 다음 step에 전달
- 일반 실패를 최대 3회 재시도
- 코드와 phase 메타데이터를 나눠 conventional commit 생성
- 결과를 `phases/<dir>/step<N>-output.json`, 상태를 `index.json`에 기록

하네스의 Codex 명령은 자동화 전용으로 승인·샌드박스와 훅 trust 확인을 우회한다. 외부에서 통제된 환경에서만 사용한다.

```bash
codex exec --json \
  --dangerously-bypass-approvals-and-sandbox \
  --dangerously-bypass-hook-trust \
  <prompt>
```

하네스 자체를 수정할 때는 다음 테스트를 실행한다.

```bash
.venv/bin/python -m pytest scripts/test_execute.py
```

### 사용량 한도 폴백

Codex가 사용량 한도로 종료된 경우에만 해당 step을 `claude -p`로 넘긴다. 일반 실패는 기존 재시도가 처리한다. 실행 에이전트는 output JSON의 `agent` 필드에 기록된다.

두 CLI가 모두 한도에 도달하면 재시도 없이 `blocked`로 종료한다(exit 2). 한도 리셋 후 해당 step의 `status`를 `pending`으로 되돌리고 `blocked_reason`을 제거한 뒤 재실행한다.

## 훅

Claude Code와 Codex는 같은 저장소 스크립트를 사용해 위험 명령과 TDD 순서를 검사한다.

- 위험 명령 검사: `scripts/hooks/bash-guard.sh`, `scripts/hooks/codex-block-dangerous.sh`
- TDD 검사: `scripts/hooks/tdd-guard.sh`, `scripts/hooks/codex-tdd-guard.sh`
- 전체 검증: `scripts/hooks/verify.sh`, `scripts/hooks/codex-verify-gate.sh`

전체 검증 Stop 훅은 매 대화 종료마다 검증하므로 대화형 세션에서는 필요에 따라 비활성화할 수 있다. 작업 완료·리뷰·PR 전 검증 의무는 훅 활성 여부와 무관하다.

### Codex 훅 설치

Codex 훅 로직은 저장소에 있고 등록은 전역 `~/.codex/hooks.json`에 둔다.

```bash
bash scripts/install-codex-hooks.sh
```

설치기는 멱등하며 기존 파일을 백업한다. 새 머신, Codex 업데이트 후, 또는 Orca가 전역 설정을 덮어쓴 뒤 다시 실행한다. 대화형 Codex에서는 `/hooks`를 열어 새 훅이나 변경된 훅을 검토하고 trust한다.

등록 명령은 실행 시점의 git 루트를 찾아 그 저장소의 `scripts/hooks/codex-*.sh`가 있을 때만 위임한다. 다른 저장소에서는 아무 작업도 하지 않는다.

이 저장소에서 검증한 Codex 0.149 동작과 설치 스크립트 호환성을 유지하기 위해 프로젝트 `.codex/hooks.json`을 별도로 만들지 않는다. 훅 matcher로 셸 도구 이름을 제한하지 않는다. 도구 이름은 버전과 기능 플래그에 따라 달라질 수 있고 각 스크립트가 대상 입력이 아니면 스스로 통과한다.
