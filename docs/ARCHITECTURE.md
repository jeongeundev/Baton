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
 ├── /agents/credit-guard  # 규칙 기반 에이전트 (A2A 서브앱) — 명의도용 차단 등록.
 │                         #   서버에는 떠 있으나 레지스트리 미등록 상태로 시작 → 심사자가 등록
 ├── /agents/card-a        # LLM 상담 AI — A카드 카드 상담: 해외·마일리지 강세 상품 카탈로그
 ├── /agents/card-b        # LLM 상담 AI — B카드 카드 상담: 생활 할인·저연회비 상품 카탈로그
 ├── /agents/card-a-loan   # LLM 상담 AI — A카드 대출 상담: 카드론·현금서비스 (즉시·고금리·소액)
 ├── /agents/bank-a-loan   # LLM 상담 AI — 은행A 대출 상담: 주택담보·전세자금 (저금리·고액·장기)
 ├── /agents/savings-d-loan # LLM 상담 AI — D저축은행 대출 상담: 중금리 신용·정책서민금융
 ├── /agents/bank-c-deposit # LLM 상담 AI — C은행 예적금 상담: 정기예금·자유적금·청년적금·파킹
 ├── /agents/bank-a-deposit # LLM 상담 AI — 은행A 예적금 상담: 주거래 우대·외화·장기 고정
 ├── /agents/savings-d-deposit # LLM 상담 AI — D저축은행 예적금 상담: 고금리 단기 예금·적금
 └── /agents/card-c        # LLM 상담 AI — C은행 카드 상담: 프리미엄·라운지 상품 카탈로그.
                           #   미등록 상태로 시작 → 심사자가 등록하면 같은 질문이 세 곳으로 나간다
                           #
                           # 같은 금융회사도 영역마다 다른 AI 를 운영한다 (A카드: 카드·대출 /
                           # C은행: 카드·예적금 / 은행A: 대출·예적금 + 사기 대응 실행). 어느 AI 로
                           # 갈지는 사용자가 목록에서 고르는 것이 아니라 허브의 capability 매칭이
                           # 정한다.
                           #
                           # 한 영역은 여러 회사가 나눠 맡고 취급 범위가 갈린다. 전세자금은 은행A
                           # 만, 청년 적금은 C은행만, 외화예금은 은행A만 취급한다 — 같은 질문에
                           # 어느 곳은 "그 상품이 없다"고 답하고 그 차이가 비교의 내용이 된다.
```

- 에이전트들은 각자 Agent Card를 노출하고 orchestrator와 A2A 프로토콜(HTTP)로 실제 통신한다. 같은 컨테이너는 배포 편의일 뿐이며, 실서비스 전환은 레지스트리의 URL 교체다.
- 이기종 증명: LLM 12 + 규칙 기반 1(credit-guard). 심사자가 직접 등록하는 에이전트 중 하나가 규칙 기반이라 "단순한 에이전트도 표준만 지키면 붙는다"는 증명을 겸한다.
- **상담과 실행은 같은 네트워크의 두 단계다.** 등록되는 것은 "실행 Agent"가 아니라 금융 AI 서비스이고, capability 가 `can_execute=false` 면 상담·정보 제공에서 끝나고 `true` 면 위임장을 거쳐 기관 상태를 바꾼다. 대표 흐름은 상담이며, 실행 workflow 는 실행 capability 를 가진 기관이 붙었을 때 열리는 다음 단계다.

## 디렉토리 구조
```
web/
├── src/app/              # 소비자: /workspace/[id] 상담 협업(대표) · /session/[id]/* 실행 위임 5단계
│                         # 기업: /corp 등록 / 요청함 / 현황
├── src/components/       # 상담: Workspace 컨테이너, 상담 AI 선택, 라우팅 카드, 기관 응답 카드
│                         # 실행: 진단 카드, Work 카드(시한 배지), 동의·위임장 카드, 활동 패널
│                         # 공통: 등록 폼, 요청함 목록, 데모 고지 배너
├── src/types/
└── src/lib/              # fetch/SSE 헬퍼

server/
├── orchestrator/
│   ├── main.py           # 사용자 API(/consult /consent /mandate /report-number /events) + 기업 API(/registry /requests /ack) + 세션 호출 제한
│   ├── consult.py        # 상담 경로: 목적→능력 매칭 → 선별 기관에 병렬 질의 → 반환값만으로 종합 (끝이 정해지지 않은 대화)
│   ├── brain.py          # 허브의 LLM: 세션 상태 읽기(tool runner) + 능력 매칭·상담 라우팅 + 응답 종합. 실행은 없다 (ADR-003)
│   ├── readmodel.py      # brain 에 노출하는 세션 읽기 모델 (실행 모듈은 이 뒤에 없다 — ADR-003)
│   ├── discovery.py      # 레지스트리 조회 + workflow step 을 수행할 기관 확정(이유 기록)
│   ├── capabilities.py   # capability 어휘 — 필드 vocabulary, 결과 타입, can_execute(상담/실행 구분)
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
│   └── db.py             # SQLite 커넥션·스키마 (audit·work·profile·registry·consent·mandate·consult 공용)
├── mydata/               # 표준 규격 모의 서버 + 합성 데이터 (규격서: developers.mydatakorea.org)
├── agents/
│   ├── common/           # A2A 서버 래퍼 + 에이전트 템플릿 골격 (모든 에이전트가 이 골격에서 생성됨을 구조로 증명)
│   │                     #   advisor.py — 상담 AI 공통: 자기 카탈로그 grounding + 검토 범위 반환
│   ├── bank_a/ bank_b/ fss_relief/    # LLM 기반 실행: 데이터 파일 + 스킬 선언
│   ├── card_a/ card_b/ card_c/        # LLM 기반 상담: 회사별 상품 카탈로그 + 스킬 선언
│   └── credit_guard/     # 규칙 기반: 절차 데이터 + 템플릿 응답
└── tests/                # 보안 공격 시나리오 차단 테스트 (미인증 등록·범위 초과·만료 위임장·주입 응답) 포함
```

## 데이터 흐름 — 상담 (대표 흐름)
```
[기업-등록] POST /registry (Agent Card URL) → registry 가 화이트리스트·카드 검증 → 통과 시 등록
[Workspace] 세션 생성(마이데이터 없이) → 금융사를 고르지 않고 목적부터 쓴다
[매칭] brain.match_capability 가 목적에 필요한 "능력"을 고른다 (기관은 고르지 않는다)
       → registry.find_by_capability 가 그 능력을 선언한 등록 기관을 결정론적으로 준다
       → 빠진 AI 와 그 이유를 함께 보여주고 사용자가 조합을 확인·조정한다
       진입이 목록이 아니라 목적인 이유: 등록이 늘어나면 목록에서 고르는 일은 성립하지 않고,
       고르는 일을 사용자에게 미루면 허브는 AI 목록에 지나지 않는다.
[스레드] 확정한 조합으로 스레드를 연다. 스레드 하나는 capability 하나에 묶인다 —
       조건 어휘가 그 영역의 것이라 카드 상담에 대출 AI 가 끼면 비교 기준이 사라진다.
[질의] 자연어 한 마디 → brain.plan_consult 가 대상·조건·목적 문장으로 나눈다
       → 라우터가 지목한 id 는 스레드 후보와 대조해 걸러진다 (지어낸 기관은 탈락)
[위임] 각 기관 정책의 requires ∩ 사용자가 말한 필드만 minimize 를 통과해 A2A 병렬 질의
       → 회사가 받겠다고 선언하지 않은 조건은 차단되고 그 사실이 응답 카드에 남는다
[응답] 각 상담 AI 는 자기 카탈로그만 보고 답한다. 반환에 검토한 상품 id 전부를 담아 범위를 밝힌다
       → LLM 이 지어낸 상품 id 는 카탈로그 대조에서 탈락하고, 사실 정보는 카탈로그 값으로 채워진다
[종합] brain.compare_advice 가 각 기관의 반환값만으로 비교 — 허브는 상품 데이터를 갖고 있지 않다
[후속] 조건 변경·기관 제외·비교 요청이 같은 스레드에서 이어진다. 대화 자체가 완결 상태다
[기업-수신] 상담도 그 기관에 들어간 요청이다 — 요청함에 전달 필드·반환 건수와 함께 도착
```

## 데이터 흐름 — 실행 위임 (실행 capability 가 등록됐을 때)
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
- **능력은 LLM 이, 기관은 레지스트리가 고른다**: 등록 기관 목록을 프롬프트에 넣어 모델이 이름으로 고르게 하면 등록이 늘어날수록 프롬프트가 커지고 선별 근거를 검증할 수 없다. 모델에 넘기는 것은 capability 목록뿐이고, "그 능력을 가진 기관"은 registry 가 결정론적으로 준다.
- **상담과 실행의 분기**: 상담은 등록 검증 + 최소화 + 감사로 성립하고, 실행은 거기에 착수 동의와 위임장을 더한다. 상태를 바꾸지 않는 요청에 실행 승인을 요구하면 승인이 무엇을 뜻하는지 흐려진다 — 이 경계는 capability 의 `can_execute` 가 강제한다.
- **선별 후 병렬 위임**: 브로드캐스트 금지. 선별 이유 기록. 위임은 병렬 — 긴급 시나리오에서 순차 처리 금지. 법이 정한 의존(은행A→은행B)만 웨이브로 나누고, 웨이브 안은 반드시 동시 실행한다 (ADR-014).
- **단일 이벤트 스트림**: 사용자 보드와 기업 요청함은 같은 Work·audit 스트림의 두 관점이다.
- **호출 보호**: 세션(테스트 계정)당 LLM 호출 제한. 초과 시 안내.
- **데모 고지**: 모든 화면에 "데모 서비스 — 실제 피해 시 112·1332" 배너 상시 노출.

## 상태 관리
- 프론트: 서버 상태는 SSE + fetch, 클라이언트 상태는 useState/useReducer. 별도 상태 라이브러리 금지.
- 백엔드: 대화 상태는 메모리(데모 세션 단위), Work·시한·감사 로그·위임장·암호화 프로필·레지스트리는 SQLite 영속화.
