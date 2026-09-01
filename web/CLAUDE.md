# Web agent guide

루트 `CLAUDE.md`에 더해 `web/` 작업에 적용한다.

- UI 작업 전 `../docs/UI_GUIDE.md`, 제품 흐름 변경 전 `../docs/PRD.md`를 읽는다.
- Next.js 15와 TypeScript strict mode를 유지한다.
- 컴포넌트는 `src/components/`, 공유 타입은 `src/types/`에 둔다.
- server의 금융 상세 mock을 직접 읽지 않고 정의된 API 경계를 사용한다.
- 모든 사용자 화면에 "데모 서비스 — 실제 피해 시 112·1332" 고지를 유지한다.
- 새 동작은 Vitest 테스트를 먼저 작성한다.

## 검증

```bash
npm run lint
npm run test
npm run build
```
