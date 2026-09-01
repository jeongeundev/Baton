# Step 0: repo-setup

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/docs/ARCHITECTURE.md` — 디렉토리 구조와 배포 형태
- `/docs/adr/README.md` — ADR-002(이중 언어 모노레포), ADR-007(단일 컨테이너 배포)
- `/CLAUDE.md` — 기술 스택과 CRITICAL 규칙
- `/scripts/hooks/verify.sh` — 매 턴 종료 시 실행되는 검증 훅 (이번 step에서 수정한다)
- `/scripts/hooks/tdd-guard.sh` — 구현 파일 작성 전 테스트 존재를 강제하는 훅 (이번 step에서 수정한다)
- `/.gitignore` — 이미 `.venv/`, `node_modules/`, `.next/`가 등록되어 있다

## 배경: 이번 step이 존재하는 이유

이 저장소에는 아직 코드가 한 줄도 없다. 그리고 검증 훅과 실제 프로젝트 구조가 어긋나 있어, 먼저 맞추지 않으면 이후 모든 step이 깨진다:

1. `verify.sh`는 **저장소 루트**에서 `package.json`을 찾고 `python3 -m pytest -q`를 실행한다. 하지만 실제 구조는 `web/package.json`과 `server/tests/`다.
2. 시스템 `python3`에는 `a2a-sdk`·`anthropic`·`cryptography`·`pytest-asyncio`가 없다. `.venv`를 만들어야 하는데, `verify.sh`는 시스템 `python3`를 보므로 그대로 두면 매 턴 검증이 깨진다.
3. `tdd-guard.sh`는 `server/agents/common/card.py`를 쓰려 할 때 `server/agents/tests/test_card.py`를 찾는다. ARCHITECTURE가 정한 `server/tests/`를 인식하지 못해 **server 하위 모든 구현 파일이 차단**된다.

## 작업

### 1. Python 가상환경과 server 패키지 골격

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
```

`server/pyproject.toml`을 만들고 아래 의존성을 명시한다 (버전은 2026-08-21 기준 확인된 값이다):

```toml
[project]
name = "baton-server"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
  "fastapi>=0.116",
  "uvicorn[standard]>=0.35",
  "a2a-sdk>=1.1,<2",
  "anthropic>=1.0,<2",
  "httpx>=0.28",
  "cryptography>=45",
  "python-dotenv>=1.1",
]

[project.optional-dependencies]
dev = ["pytest>=9", "pytest-asyncio>=1.4"]

[tool.pytest.ini_options]
pythonpath = [".."]
testpaths = ["tests"]
asyncio_mode = "auto"
```

설치: `.venv/bin/python -m pip install -e "server[dev]"`

디렉토리 골격을 만든다 (전부 빈 `__init__.py` 포함):

```
server/__init__.py
server/agents/__init__.py
server/agents/common/__init__.py
server/mydata/__init__.py
server/orchestrator/__init__.py
server/tests/__init__.py
server/tests/test_smoke.py
```

`server/tests/test_smoke.py`는 `import server.agents.common`, `import server.mydata`, `import server.orchestrator`가 성공하는지 확인하는 테스트를 담는다. 이 테스트의 목적은 pythonpath 설정이 실제로 동작함을 증명하는 것이다.

### 2. 루트 검증 인프라

`/pyproject.toml` (루트 — pytest 설정 전용, 패키지 정의가 아니다):

```toml
[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["server/tests", "scripts"]
asyncio_mode = "auto"
norecursedirs = [".venv", "node_modules", ".next", ".git", "phases"]
```

`testpaths`에 `scripts`를 반드시 포함하라. 이유: 기존 `scripts/test_execute.py`가 계속 실행되어야 하며, 빠뜨리면 하네스 자체의 회귀를 놓친다.

`/package.json` (루트 — web으로 넘기는 프록시):

```json
{
  "name": "baton",
  "private": true,
  "scripts": {
    "lint": "npm --prefix web run lint",
    "test": "npm --prefix web run test"
  }
}
```

`build` 스크립트를 루트에 넣지 마라. 이유: `verify.sh`는 루트 `package.json`에 정의된 스크립트를 매 턴 실행하는데, Next 프로덕션 빌드는 10~30초가 걸려 모든 턴을 그만큼 느리게 만든다. 빌드는 각 step의 AC에서 `cd web && npm run build`로 명시적으로 검증한다.

`/.env.example`:

```
ANTHROPIC_API_KEY=
NEXT_PUBLIC_API_BASE=http://localhost:8000
```

### 3. web 스캐폴딩 (수동 — create-next-app을 쓰지 마라)

`npx create-next-app`을 실행하지 마라. 이유: 대화형 프롬프트가 뜨면 이 세션은 응답할 수 없어 타임아웃까지 멈춘다. 또한 이미 git 저장소 안이라 `--no-git` 누락 시 저장소를 건드린다. 아래 파일을 직접 작성하고 `npm install`만 실행하라.

`web/package.json` — 확인된 버전으로 고정한다:

```json
{
  "name": "web",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "lint": "eslint",
    "test": "vitest run --passWithNoTests"
  },
  "dependencies": {
    "next": "15.5.23",
    "react": "19.2.8",
    "react-dom": "19.2.8"
  },
  "devDependencies": {
    "@eslint/eslintrc": "^3",
    "@tailwindcss/postcss": "4.3.3",
    "@testing-library/jest-dom": "7.0.1",
    "@testing-library/react": "16.3.2",
    "@types/node": "22.20.1",
    "@types/react": "19.2.18",
    "@types/react-dom": "19.2.18",
    "@vitejs/plugin-react": "6.1.0",
    "eslint": "9.39.5",
    "eslint-config-next": "15.5.23",
    "jsdom": "30.0.1",
    "tailwindcss": "4.3.3",
    "typescript": "5.9.3",
    "vitest": "4.1.11"
  }
}
```

`typescript`는 5.9.3으로 고정하라. 이유: 최신 태그는 TypeScript 7이며 Next 15.5와의 호환이 검증되지 않았다. `eslint-config-next`도 15.5.23으로 고정하라 — 최신 태그는 16.x(Next 16용)다.

나머지 파일:

- `web/tsconfig.json` — **strict mode 필수**(CLAUDE.md 기술 스택), `paths`에 `"@/*": ["./src/*"]`, `moduleResolution: "bundler"`, `jsx: "preserve"`, Next 플러그인 포함
- `web/next.config.ts` — 최소 설정
- `web/postcss.config.mjs` — `{ plugins: { "@tailwindcss/postcss": {} } }` (Tailwind v4는 `tailwind.config.ts`를 쓰지 않는다)
- `web/eslint.config.mjs` — flat config. `@eslint/eslintrc`의 `FlatCompat`으로 `next/core-web-vitals`와 `next/typescript`를 확장하고, `.next/**`·`node_modules/**`를 ignores에 넣어라
- `web/vitest.config.mts` — `@vitejs/plugin-react`, `environment: "jsdom"`, `globals: true`, `setupFiles: ["./vitest.setup.ts"]`, `@/*` alias를 tsconfig와 동일하게
- `web/vitest.setup.ts` — `import "@testing-library/jest-dom/vitest"`
- `web/src/app/globals.css` — `@import "tailwindcss";` 만. UI 색상 토큰은 이번 step에서 정의하지 마라 (task 2의 design-system step 소관)
- `web/src/app/layout.tsx` — 다크모드 고정(`<html lang="ko">`, body에 배경 `#0a0a0a`/기본 텍스트). 데모 고지 배너는 이번 step에서 만들지 마라
- `web/src/app/page.tsx` — 플레이스홀더 한 줄
- `web/src/app/page.test.tsx` — `page.tsx`가 렌더되는지 확인하는 스모크 테스트. 이 테스트의 목적은 vitest+jsdom+RTL 설정이 실제로 동작함을 증명하는 것이다

### 4. verify.sh 수정 — .venv 감지

`scripts/hooks/verify.sh`의 Python 실행부를 수정한다. `.venv/bin/python`이 있으면 그것을 쓰고, 없으면 기존대로 시스템 `python3`로 폴백한다:

```bash
PY=python3
if [ -x "$ROOT/.venv/bin/python" ]; then PY="$ROOT/.venv/bin/python"; fi
```

그리고 기존의 `python3 -c 'import pytest'` 검사와 `run "pytest" python3 -m pytest -q` 를 `"$PY"`를 쓰도록 바꾼다. 폴백 분기를 지우지 마라 — venv가 없는 환경에서도 훅이 조용히 통과해야 한다.

### 5. tdd-guard.sh 수정 — server/tests/ 경로 인식

`scripts/hooks/tdd-guard.sh`의 `*.py)` 분기에 탐색 경로를 하나 추가한다. 현재는 `${PROJECT_ROOT}/tests/test_${BASENAME}.py`까지만 찾는데, 이 프로젝트는 ARCHITECTURE에 따라 `server/tests/`에 테스트를 모은다:

```bash
if [ "$TEST_FOUND" = false ]; then
  if [ -f "${PROJECT_ROOT}/server/tests/test_${BASENAME}.py" ]; then
    TEST_FOUND=true
  fi
fi
```

기존 탐색 경로를 지우거나 바꾸지 마라. 추가만 하라.

### 6. CLAUDE.md 명령어 섹션 갱신

`CLAUDE.md`의 `## 명령어` 섹션을 위에서 확정한 실제 커맨드로 갱신한다:

```
cd web && npm run dev            # 프론트 개발 서버 (:3000)
cd web && npm run build          # 프론트 프로덕션 빌드
npm run lint                     # ESLint (루트 → web 프록시)
npm run test                     # 프론트 테스트 (루트 → web 프록시)
.venv/bin/python -m pytest -q    # 백엔드 + 하네스 테스트 (루트에서 실행)
.venv/bin/python server/run.py   # 서버 일괄 기동 (:8000) — step 5에서 생성
```

`## 명령어` 섹션 외의 CLAUDE.md 내용은 건드리지 마라.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q     # server 스모크 + scripts/test_execute.py 통과
npm run lint                      # ESLint 에러 없음
npm run test                      # vitest 통과 (page 렌더 스모크 포함)
cd web && npm run build           # Next 프로덕션 빌드 성공
```

## 검증 절차

1. 위 AC 커맨드를 전부 실행한다. `npm run lint`와 `npm run test`는 **저장소 루트에서** 실행해 프록시가 동작하는지 확인하라.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md의 `web/`·`server/` 디렉토리 구조를 따르는가?
   - 기술 스택이 CLAUDE.md와 일치하는가 (Next.js 15, TypeScript strict, Tailwind, Python 3.13, FastAPI, a2a-sdk ≥1.1, anthropic SDK)?
   - `.venv/`가 `.gitignore`에 있어 커밋되지 않는가?
3. 결과에 따라 `phases/0-foundation/index.json`의 step 0을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- `npx create-next-app`을 실행하지 마라. 이유: 대화형 프롬프트에 응답할 수 없어 세션이 타임아웃까지 멈추고, 이미 git 저장소 안이라 저장소 상태를 건드린다.
- 루트 `package.json`에 `build` 스크립트를 넣지 마라. 이유: `verify.sh`가 매 턴 Next 빌드를 실행해 모든 턴이 10~30초씩 느려진다.
- `tailwind.config.ts`를 만들지 마라. 이유: Tailwind v4는 CSS-first 설정이며 config 파일을 쓰지 않는다.
- UI 색상 토큰·데모 고지 배너·컴포넌트를 만들지 마라. 이유: task 2의 design-system step 소관이며, 지금 만들면 UI_GUIDE 검토 없이 굳는다.
- `server/orchestrator/`와 `server/mydata/`에 `__init__.py` 외의 구현을 넣지 마라. 이유: 각각 task 1과 이 task의 step 4 소관이다.
- `.venv`를 git에 커밋하지 마라.
- `verify.sh`·`tdd-guard.sh`에서 기존 분기를 삭제하지 마라. 추가만 하라. 이유: 다른 환경(venv 없음, 다른 테스트 경로)에서도 훅이 동작해야 한다.
- 기존 테스트(`scripts/test_execute.py`)를 깨뜨리지 마라.
