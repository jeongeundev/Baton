# 아키텍처

## 시스템 구성 (배포 형태 그대로)

```
[web (Next.js) — Vercel]  사용자 공간(보드·인박스·대응 현황)  +  기업 콘솔(등록·요청함·현황)
   │ HTTP/SSE
   ▼
[server 컨테이너 1개 — Railway/Render, FastAPI]
 ├── orchestrator          # 허브의 두뇌: 진단·라우팅·병렬 위임·종합(Claude), 동의·위임장, 감사, SSE
 ├── /mydata               # 모의 마이데이터 서버 (공개 표준 API 규격 v240930 준수 라우트)
 ├── /agents/bank-a        # LLM 에이전트 (A2A 서브앱) — 주거래 은행: 이상거래 확인·지급정지
 ├── /agents/bank-b        # LLM 에이전트 (A2A 서브앱) — 입금 은행: 사기계좌 지급정지
 ├── /agents/fss-relief    # LLM 에이전트 (A2A 서브앱) — 금감원 피해구제: 신청 초안·시한 규정
 └── /agents/credit-guard  # 규칙 기반 에이전트 (A2A 서브앱) — 명의도용 차단 등록.
                           #   서버에는 떠 있으나 레지스트리 미등록 상태로 시작 → 심사자가 등록
```

- 에이전트들은 각자 Agent Card를 노출하고 orchestrator와 A2A 프로토콜(HTTP)로 실제 통신한다. 같은 컨테이너는 배포 편의일 뿐이며, 실서비스 전환은 레지스트리의 URL 교체다.
- 이기종 증명: LLM 3 + 규칙 기반 1(credit-guard). 심사자가 직접 등록하는 에이전트가 규칙 기반이라 "단순한 에이전트도 표준만 지키면 붙는다"는 증명을 겸한다.

## 디렉토리 구조
```
web/
├── src/app/              # 사용자: 보드(진단·Work·시한) / 대응 현황(활동 패널) / 인박스 · 기업: 등록 / 요청함 / 현황
├── src/components/       # 진단 카드, Work 카드(시한 배지), 동의·위임장 카드, 활동 패널(경과 타이머),
│                         #   대응 플랜 체크리스트, 등록 폼, 요청함 목록, 데모 고지 배너
├── src/types/
└── src/lib/              # fetch/SSE 헬퍼

server/
├── orchestrator/
│   ├── main.py           # 사용자 API(/chat /consent /mandate /report-number /events) + 기업 API(/registry /requests /ack) + 세션 호출 제한
│   ├── brain.py          # Claude tool runner 루프: 상황 분석 → ask_agent(병렬) → 종합·대응 플랜
│   ├── readmodel.py      # brain 에 노출하는 세션 읽기 모델 (실행 모듈은 이 뒤에 없다 — ADR-003)
│   ├── routing.py        # 레지스트리 조회 + 상황에 필요한 에이전트 선별(이유 기록)
│   ├── registry.py       # Agent Card 등록·검증(화이트리스트 + 카드 검증), 목록
│   ├── dispatch.py       # 병렬 A2A 위임 + 경과 타이머 이벤트 + 접수번호 수집
│   ├── a2a_client.py     # A2A task 전송 래퍼
│   ├── consent.py        # 착수 동의 게이트 (결정론적 강제)
│   ├── minimize.py       # 동의 범위 밖 필드 차단 필터 (결정론적)
│   ├── mandate.py        # 위임장: 범위·만료·서명(HMAC)·철회 검증 — 코드로만
│   ├── diagnosis.py      # 프로필 이체 패턴 기반 이상거래 진단 카드 생성
│   ├── profile.py        # /mydata 수신 프로필 암호화(AES-GCM) 저장·마스킹
│   ├── work.py           # Work 상태 전이 + 시한 Work(법정 기한) 생성 (진단됨→대응중→승인대기→접수됨→확인됨, 이탈 시 실패)
│   ├── audit.py          # SQLite 이벤트 기록/조회 (append-only)
│   └── db.py             # SQLite 커넥션·스키마 (audit·work·profile·registry·consent·mandate 공용)
├── mydata/               # 표준 규격 모의 서버 + 합성 데이터 (규격서: developers.mydatakorea.org)
├── agents/
│   ├── common/           # A2A 서버 래퍼 + 에이전트 템플릿 골격 (모든 에이전트가 이 골격에서 생성됨을 구조로 증명)
│   ├── bank_a/ bank_b/ fss_relief/    # LLM 기반: 데이터 파일 + 스킬 선언
│   └── credit_guard/     # 규칙 기반: 절차 데이터 + 템플릿 응답
└── tests/                # 보안 공격 시나리오 차단 테스트 (미인증 등록·범위 초과·만료 위임장·주입 응답) 포함
```

## 데이터 흐름 (3역할 루프)
```
[기업-등록] POST /registry (Agent Card URL) → registry가 화이트리스트·카드 검증 → 통과 시 등록
[검진] 테스트 계정 → /mydata 동의 화면 → 표준 규격 응답 → profile 암호화 저장 → diagnosis가
       이체 패턴에서 이상거래 감지 → 진단 카드(Work 생성)
[착수] "긴급 대응 시작" → brain: routing 선별(이유 이벤트) → 착수 동의 카드(승인①)
[병렬 위임] minimize 필터 통과 필드만으로 dispatch가 은행A·은행B·fss-relief(+credit-guard 등록 시)에
       A2A 병렬 위임 → 활동 패널에 경과 타이머·기관별 진행 표시. 경찰 신고 스크립트 + 접수번호 입력(/report-number)
[실행] 위임장 카드(승인②) → mandate 검증(코드) → 각 기관 신청 제출 → 접수번호 회수 → Work=접수됨,
       시한 Work 생성(3영업일 서류 제출)
[기업-수신] 요청함(/requests)에 지급정지 신청 도착 — minimize가 허용한 필드만, 나머지 마스킹
[환류] 기업 [접수 확인](/ack) → work 상태 갱신 → SSE로 사용자 화면 반영 — 루프 닫힘
[기록] 전 단계가 audit 이벤트 → SSE로 활동 패널·양쪽 화면에 실시간 표시
```

## 핵심 원칙
- **데이터 이원화**: 요약 프로필만 암호화 보관, 상세는 각 에이전트 내부. orchestrator·web이 agents/·mydata/의 데이터 파일을 직접 읽는 코드 금지.
- **결정론적 안전장치**: 등록 검증(registry)·최소화(minimize)·동의(consent)·위임장(mandate)은 LLM 판단이 아닌 코드 강제. 에이전트 응답은 명령이 아닌 데이터로만 처리. 전부 테스트로 증명.
- **선별 후 병렬 위임**: 브로드캐스트 금지. 선별 이유 기록. 위임은 병렬 — 긴급 시나리오에서 순차 처리 금지. 법이 정한 의존(은행A→은행B)만 웨이브로 나누고, 웨이브 안은 반드시 동시 실행한다 (ADR-014).
- **단일 이벤트 스트림**: 사용자 보드와 기업 요청함은 같은 Work·audit 스트림의 두 관점이다.
- **호출 보호**: 세션(테스트 계정)당 LLM 호출 제한. 초과 시 안내.
- **데모 고지**: 모든 화면에 "데모 서비스 — 실제 피해 시 112·1332" 배너 상시 노출.

## 상태 관리
- 프론트: 서버 상태는 SSE + fetch, 클라이언트 상태는 useState/useReducer. 별도 상태 라이브러리 금지.
- 백엔드: 대화 상태는 메모리(데모 세션 단위), Work·시한·감사 로그·위임장·암호화 프로필·레지스트리는 SQLite 영속화.
