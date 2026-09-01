# Step 3: diagnosis

## 읽어야 할 파일

먼저 아래 파일들을 읽고 프로젝트의 아키텍처와 설계 의도를 파악하라:

- `/CLAUDE.md`
- `/docs/PRD.md` — 「심사자 여정」 2번의 진단 카드 문구: **"⚠ 이상거래 의심: 오늘 14:02 498만원 이체 — 평소 패턴과 다름"**(묻기 전에 발견)
- `/docs/ARCHITECTURE.md` — orchestrator 트리의 `diagnosis.py` 줄, 「데이터 흐름」 [검진]
- `/docs/adr/README.md` — ADR-004, ADR-012
- **이전 step 산출물**: `/server/orchestrator/profile.py`(`load_profile` 이 주는 요약 프로필 구조), `/server/orchestrator/work.py`, `/server/orchestrator/audit.py`
- `/server/mydata/server.py` — 거래 레코드의 규격 필드(`trans_dtime`·`trans_type`·`trans_class`·`trans_amt`·`balance_amt`·`trans_memo`)와 거래유형 코드표

이전 step 에서 만들어진 코드를 꼼꼼히 읽고, 설계 의도를 이해한 뒤 작업하라.

## 작업

`server/orchestrator/diagnosis.py` 하나를 만든다. **규칙 기반·결정론적**이다. 같은 프로필이면 몇 번을 돌려도 같은 카드가 나와야 한다 — 심사 중 시연이 흔들리면 안 된다.

### 1) 진단 규칙

`load_profile(session_id)["transactions"]` 의 **출금 거래**(`trans_type == "02"`)만 본다. "오늘"의 기준 날짜는 프로필의 `fetched_at` 이다(`date.today()` 를 직접 부르지 마라 — 저장된 프로필과 시점이 어긋난다).

신호(signal)는 각각 독립적으로 켜고 끈다. 최소 아래 4개를 구현한다:

| id | 조건 | evidence 에 담을 것 |
|---|---|---|
| `amount_outlier` | 금액이 나머지 출금 거래 최대액의 `OUTLIER_MULTIPLIER`(=3.0)배 이상 | 해당 금액, 평소 최대액 |
| `first_time_counterparty` | 같은 `trans_memo` 가 조회 기간의 다른 거래에 없다 | 조회 기간 |
| `non_recurring_channel` | `trans_class` 가 정기 이체(`자동이체`)가 아니다 | 실제 `trans_class` |
| `same_day` | `trans_dtime` 의 날짜가 기준일과 같다 | 발생 시각 |

판정: `amount_outlier` 가 켜져 있고 신호가 `MIN_SIGNALS`(=2)개 이상이면 `suspicious = True`. 후보가 여러 건이면 금액이 가장 큰 1건을 고른다. 임계 상수는 모듈 상수로 두고 근거를 주석으로 남겨라(합성 데이터의 정기 출금 최대는 650,000원, 이상거래는 4,980,000원이다).

`confidence` 는 켜진 신호 수로 정한다: 4개=`high`, 3개=`medium`, 그 외=`low`.

### 2) 진단 카드와 Work

```python
@dataclass(frozen=True)
class DiagnosisResult:
    card: dict
    work: Work | None      # suspicious 가 아니면 None

def diagnose(session_id: str) -> DiagnosisResult: ...
```

카드 구조:

```python
{
  "suspicious": bool,
  "transaction": {"occurred_at": str, "amount_krw": int, "channel": str, "counterparty_masked": str} | None,
  "signals": [{"id": str, "label": str, "evidence": dict}],
  "baseline": {"withdrawal_max_krw": int, "withdrawal_median_krw": int, "reviewed_count": int, "period": dict},
  "confidence": str,
  "summary": str,
}
```

- `summary` 는 f-string 포맷이다. 기준일과 같은 날이면 "오늘"로 쓴다: `⚠ 이상거래 의심: 오늘 14:02 498만원 이체 — 평소 패턴과 다름`. 금액은 만원 단위로 줄여 쓰는 헬퍼(`4_980_000 → "498만원"`)를 두고, 만원으로 떨어지지 않으면 원 단위로 적어라.
- `counterparty_masked` 는 `trans_memo` 를 마스킹한 값이다(`박지훈` → `박*훈`). 원문을 카드·Work·audit 어디에도 넣지 마라.
- `suspicious` 면 `work.create_work(kind=DIAGNOSIS, status=DIAGNOSED, title=summary, detail=card)` 로 Work 를 만든다. 아니면 Work 를 만들지 않는다.
- `audit.record(type=DIAGNOSED, actor="hub", work_id=...)` 를 남긴다.
- 프로필이 없으면 `ValueError` 로 명확히 실패한다(빈 카드를 지어내지 마라).

### 3) 테스트 — `server/tests/test_diagnosis.py`

`profile.fetch_profile` 로 실제 합성 데이터를 받아 저장한 뒤 진단한다(step 2 테스트의 ASGI 방식 재사용). 최소한 다음을 증명하라:

- 합성 프로필 진단 결과가 `suspicious=True`, 금액 4,980,000원, `signals` 에 `amount_outlier` 와 `first_time_counterparty` 포함, Work 1건이 `DIAGNOSED` 로 생성.
- 같은 프로필을 두 번 진단하면 카드가 **동일하다**(결정론).
- 이상거래 레코드를 제거한 프로필은 `suspicious=False` 이고 Work 가 생기지 않는다.
- 카드·Work·audit 어디에도 `박지훈` 원문이 없다.
- `summary` 가 `⚠ 이상거래 의심:` 으로 시작하고 `498만원` 을 포함한다.

## Acceptance Criteria

```bash
.venv/bin/python -m pytest -q
```

## 검증 절차

1. 위 AC 커맨드를 실행한다.
2. 아키텍처 체크리스트를 확인한다:
   - ARCHITECTURE.md 디렉토리 구조를 따르는가?
   - ADR 기술 스택을 벗어나지 않았는가?
   - CLAUDE.md CRITICAL 규칙을 위반하지 않았는가? — `grep -rn "llm\|anthropic\|a2a" server/orchestrator/diagnosis.py` 가 비어 있어야 한다.
3. 결과에 따라 `phases/1-orchestrator-core/index.json` 의 해당 step 을 업데이트한다:
   - 성공 → `"status": "completed"`, `"summary": "산출물 한 줄 요약"`
   - 수정 3회 시도 후에도 실패 → `"status": "error"`, `"error_message": "구체적 에러 내용"`
   - 사용자 개입 필요 → `"status": "blocked"`, `"blocked_reason": "구체적 사유"` 후 즉시 중단

## 금지사항

- 진단에 LLM 을 쓰지 마라. 이유: 진단 카드는 심사 시연의 첫 장면이고 매번 같아야 한다. 재현 불가능한 판단은 데모 리스크다.
- `bank_a` 의 `check_suspicious_transfer` 를 호출하지 마라. 이유: 그것은 착수 동의 이후의 위임 소관(step 6)이다. 진단은 허브가 마이데이터 요약만으로 먼저 발견해야 "묻기 전에 발견"이 성립한다.
- `date.today()`·`datetime.now()` 로 기준일을 잡지 마라. 이유: 저장된 프로필의 `fetched_at` 과 어긋나면 `same_day` 신호가 임의로 흔들린다.
- 거래 상대 원문(`trans_memo`)을 카드·Work·audit 에 넣지 마라.
- `server/agents/**`·`server/mydata/**`·`server/run.py` 를 수정하지 마라.
- 기존 테스트를 깨뜨리지 마라.
