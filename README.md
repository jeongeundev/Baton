# Baton (바통)

Baton은 금융기관이 등록한 AI Agent 들을 A2A 표준으로 잇는 위임 실행 네트워크입니다.
사용자는 필요한 Agent 를 자기 Workspace 에 골라 넣고, 그 조합으로 성립하는 협업을 실행합니다.
허브는 동의한 항목만 정해진 Agent 에게 전달하고, Agent 끼리 결과를 넘겨 업무를 끝내며,
전달 내역을 감사 로그에 남깁니다. 이 저장소는 2026 금융 AI Challenge 출품용 데모입니다.

> **데모 서비스 — 실제 피해 시 112·1332**

## 로컬 실행

```bash
# 최초 1회
uv venv .venv --python 3.13
uv pip install --python .venv/bin/python -e "server[dev]"
npm --prefix web install

# 서버와 web
.venv/bin/python server/run.py
npm --prefix web run dev

# 전체 검증
npm run lint
npm run test
.venv/bin/python -m pytest -q
```

## 오픈소스 의존성 라이선스

직접 의존성만 기재했습니다. Python 패키지는 설치된 배포판 메타데이터와 PyPI의
`license_expression`, npm 패키지는 npm 레지스트리의 `license` 필드로 확인했습니다.

### 서버

| 패키지 | 용도 | 라이선스 |
|---|---|---|
| fastapi | HTTP 서버 및 라우팅 | MIT |
| uvicorn | ASGI 서버 | BSD-3-Clause |
| a2a-sdk | A2A 카드·클라이언트·서버 프로토콜 | Apache-2.0 |
| anthropic | Claude LLM 호출 | MIT |
| httpx | 비동기 HTTP 통신 | BSD-3-Clause |
| cryptography | 프로필 AES-GCM 암호화 | Apache-2.0 OR BSD-3-Clause |
| python-dotenv | 로컬 환경변수 로딩 | BSD-3-Clause |
| pytest | Python 테스트 실행 | MIT |
| pytest-asyncio | 비동기 pytest 지원 | Apache-2.0 |

### Web

| 패키지 | 용도 | 라이선스 |
|---|---|---|
| next | React 웹 프레임워크 | MIT |
| react | UI 런타임 | MIT |
| react-dom | React DOM 렌더링 | MIT |
| @eslint/eslintrc | ESLint 설정 호환 | MIT |
| @tailwindcss/postcss | Tailwind PostCSS 연동 | MIT |
| @testing-library/jest-dom | DOM 테스트 matcher | MIT |
| @testing-library/react | React UI 테스트 | MIT |
| @types/node | Node.js TypeScript 타입 | MIT |
| @types/react | React TypeScript 타입 | MIT |
| @types/react-dom | React DOM TypeScript 타입 | MIT |
| @vitejs/plugin-react | Vitest/Vite React 변환 | MIT |
| eslint | 정적 분석 | MIT |
| eslint-config-next | Next.js ESLint 규칙 | MIT |
| jsdom | 테스트 DOM 환경 | MIT |
| tailwindcss | CSS 유틸리티 프레임워크 | MIT |
| typescript | TypeScript 컴파일러 | Apache-2.0 |
| vitest | Web 테스트 실행 | MIT |

## 문서

- [제품 요구사항](docs/PRD.md)
- [아키텍처](docs/ARCHITECTURE.md)
- [Architecture Decision Records](docs/adr/README.md)
- [금융사기 대응 절차 검증표](docs/PROCESS.md)
- [배포 절차](docs/DEPLOY.md)
