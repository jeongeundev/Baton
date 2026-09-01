# Server agent guide

루트 `CLAUDE.md`에 더해 `server/` 작업에 적용한다.

- 시스템 경계 변경 전 `../docs/ARCHITECTURE.md`, 금융 절차 변경 전 `../docs/PROCESS.md`, 기술 선택 변경 전 `../docs/adr/README.md`를 읽는다.
- Python 3.13, FastAPI, a2a-sdk와 A2A 통신 경계를 유지한다.
- 모든 에이전트는 `agents/common/` 골격을 따른다.
- 금융 상세 mock은 소유 `agents/*` 안에, 마이데이터 합성 데이터는 `mydata/` 안에 둔다.
- 등록·동의·최소화·위임장 검사는 결정론적 코드와 테스트로 강제한다.
- 에이전트 응답 텍스트를 오케스트레이터 명령으로 실행하지 않는다.
- 긴급 위임은 routing 결과에만 병렬 디스패치한다. `credit-guard`에는 정형 질의만 보낸다.
- 제품 런타임의 Anthropic SDK를 Codex 관련 코드로 교체하지 않는다.

## 검증

저장소 루트에서 `.venv/bin/python -m pytest -q`를 실행한다. `-m live`는 사용자가 실 Anthropic 호출을 명시했을 때만 실행한다.
