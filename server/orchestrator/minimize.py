"""전달 필드 최소화 — 동의 범위 밖 필드는 에이전트에게 나가지 않는다 (보안 4계층 중 통신).

허브가 마이데이터에서 받아 둔 것과 사용자가 입력한 것을 그대로 각 기관에 넘기면, "허브는
최소만 보관하고 필요한 것만 묻는다"(ADR-004)는 주장이 통신 단계에서 무너진다. 그래서 위임
payload 는 반드시 이 필터를 통과한 것만 쓴다.

통과 조건은 두 겹의 교집합이다.
  ① 에이전트가 자기 스킬을 수행하는 데 실제로 요구하는 필드 (AGENT_FIELD_SCOPES)
  ② 사용자가 착수 동의에서 승인한 필드 (consent_scope)
한쪽만 만족하는 필드는 나가지 않는다 — ①만 보면 사용자의 승인이 장식이 되고, ②만 보면
허브가 기관에 필요 없는 정보를 넘기게 된다.

범위는 잎 경로를 전부 열거한다. `victim.*` 같은 와일드카드를 두지 않는 이유는, 서식에 없던
하위 필드가 payload 에 새로 끼어들었을 때 기본값이 "통과"가 아니라 "차단"이어야 하기 때문이다.

같은 이유로 잎 값이 컨테이너(list·tuple·set)면 경로가 범위에 있어도 차단한다. 범위표의 잎은
전부 스칼라이므로(PROCESS.md 의 법정 서식이 그렇다) 컨테이너를 통과시키면 그 안에 무엇이
들어 있든 경로 하나로 대조 없이 나가고, 차단 기록조차 남지 않는다. 리스트가 정말 필요한
항목이 생기면 그때 범위표에 명시적으로 넣는 것이 순서다.

각 범위의 근거는 에이전트가 선언한 요구 항목과 docs/PROCESS.md 의 법정 서식이다. 여기에
값을 적어 두는 것은 중복이 아니라 경계다 — 오케스트레이터는 에이전트의 데이터 파일을 읽지
않는다 (ADR-004).
"""

from server.orchestrator import audit

# 잎 값이 이 중 하나면 범위 대조가 성립하지 않는다 — 경로 하나 뒤에 내용이 숨는다
CONTAINER_TYPES = (list, tuple, set)

AGENT_FIELD_SCOPES: dict[str, frozenset[str]] = {
    # 시행령 제3조제2항 전단 — 전화·구술 신청 시 확인하는 피해내역. damage_transfer 의
    # 시각·금액은 허브가 마이데이터로 이미 알고 은행A 내부 이체 특정에만 쓴다 (ADR-004).
    "bank-a": frozenset(
        {
            "victim_name",
            "victim_birth_date",
            "victim_contact",
            "victim_address",
            "damage_detail",
            "claim_reason",
            "damage_transfer.occurred_at",
            "damage_transfer.amount_krw",
        }
    ),
    # 별지 제2호서식 지급정지요청서(금융회사용). requester_* 는 요청 주체가 송금은행임을
    # 확인시키는 값이고, 은행A 응답에서 코드가 옮겨 온다 (ADR-014)
    "bank-b": frozenset(
        {
            "requester_institution",
            "requester_receipt_number",
            "target_account.bank",
            "target_account.account_number",
            "request_reason",
            "victim.name",
            "victim.birth_date",
            "victim.contact",
            "officer.name",
            "officer.position",
            "officer.contact",
            "deposit.occurred_at",
            "deposit.amount_krw",
        }
    ),
    # 별지 제1호서식 피해구제신청서 — fss-relief 가 선언한 서식 섹션과 같은 구성이다
    "fss-relief": frozenset(
        {
            "victim.name",
            "victim.birth_date",
            "victim.address",
            "victim.phone",
            "victim.mobile",
            "victim.email",
            "transfer.bank",
            "transfer.branch",
            "transfer.product",
            "transfer.account_number",
            "transfer.holder",
            "transfer.occurred_at",
            "transfer.amount_krw",
            "fraud_account.bank",
            "fraud_account.account_number",
            "fraud_account.holder",
            "fraud_account.deposited_at",
            "fraud_account.amount_krw",
            "refund_account.bank",
            "refund_account.account_number",
            "refund_account.holder",
            "claim_reason",
        }
    ),
    # pd.fss.or.kr 유의사항의 수집 항목 4종. 주민등록번호가 있는 범위는 여기뿐이다 —
    # 같은 세션의 같은 사용자 정보라도 은행A·은행B·금감원에는 나가지 않는다
    "credit-guard": frozenset(
        {
            "name",
            "resident_registration_number",
            "mobile_phone",
            "phone",
        }
    ),
}


def filter_payload(payload: dict, *, agent_id: str, session_id: str, consent_scope: dict) -> dict:
    """두 범위의 교집합에 있는 필드만으로 새 payload 를 조립한다. 입력은 건드리지 않는다.

    모르는 agent_id 는 범위가 비어 있으므로 전부 차단된다 — 허브가 무엇이 필요한지 모르는
    상대에게 사용자 정보를 넘기는 경로는 없다.
    """
    allowed = AGENT_FIELD_SCOPES.get(agent_id, frozenset()) & frozenset(
        consent_scope.get("fields", {}).get(agent_id, ())
    )

    passed: dict = {}
    blocked: list[str] = []
    for path, value in leaves(payload):
        if path in allowed and not isinstance(value, CONTAINER_TYPES):
            _put(passed, path, value)
        else:
            blocked.append(path)

    if blocked:
        audit.record(
            session_id=session_id,
            actor="hub",
            type=audit.FIELD_BLOCKED,
            # 경로만 남긴다 — 차단한 값을 로그에 적으면 차단이 무의미해진다
            detail={"agent_id": agent_id, "blocked_fields": sorted(blocked)},
        )
    return passed


def leaves(payload: dict, prefix: str = "") -> list[tuple[str, object]]:
    """중첩 dict 를 점 표기 잎 경로로 펼친다 — 범위 대조는 잎 단위로만 한다.

    감사 로그가 "이 에이전트에 어떤 필드가 나갔는가"를 적을 때도 같은 경로 표기를 써야
    범위표·차단 기록·전달 기록이 같은 말을 한다 (dispatch 의 DELEGATION_STARTED).
    """
    flattened: list[tuple[str, object]] = []
    for key, value in payload.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            flattened.extend(leaves(value, prefix=f"{path}."))
        else:
            flattened.append((path, value))
    return flattened


def _put(target: dict, path: str, value: object) -> None:
    head, _, tail = path.partition(".")
    if not tail:
        target[head] = value
        return
    _put(target.setdefault(head, {}), tail, value)
