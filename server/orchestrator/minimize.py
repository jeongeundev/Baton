"""전달 필드 최소화 — 동의 범위 밖 필드는 에이전트에게 나가지 않는다 (보안 4계층 중 통신).

허브가 마이데이터에서 받아 둔 것과 사용자가 입력한 것을 그대로 각 기관에 넘기면, "허브는
최소만 보관하고 필요한 것만 묻는다"(ADR-004)는 주장이 통신 단계에서 무너진다. 그래서 위임
payload 는 반드시 이 필터를 통과한 것만 쓴다.

통과 조건은 두 겹의 교집합이다.
  ① 기관이 Agent Card 정책으로 선언한 스킬 요구 필드
  ② 사용자가 착수 동의에서 승인한 필드 (consent_scope)
한쪽만 만족하는 필드는 나가지 않는다 — ①만 보면 사용자의 승인이 장식이 되고, ②만 보면
허브가 기관에 필요 없는 정보를 넘기게 된다.

범위는 잎 경로를 전부 열거한다. `victim.*` 같은 와일드카드를 두지 않는 이유는, 서식에 없던
하위 필드가 payload 에 새로 끼어들었을 때 기본값이 "통과"가 아니라 "차단"이어야 하기 때문이다.

같은 이유로 잎 값이 컨테이너(list·tuple·set)면 경로가 범위에 있어도 차단한다. 범위표의 잎은
전부 스칼라이므로(PROCESS.md 의 법정 서식이 그렇다) 컨테이너를 통과시키면 그 안에 무엇이
들어 있든 경로 하나로 대조 없이 나가고, 차단 기록조차 남지 않는다. 리스트가 정말 필요한
항목이 생기면 그때 범위표에 명시적으로 넣는 것이 순서다.

요구 범위는 등록된 기관의 정책에서 오며 오케스트레이터는 에이전트 데이터 파일을 읽지 않는다.
"""

from server.orchestrator import audit

# 잎 값이 이 중 하나면 범위 대조가 성립하지 않는다 — 경로 하나 뒤에 내용이 숨는다
CONTAINER_TYPES = (list, tuple, set)

def filter_payload(
    payload: dict, *, requires: frozenset[str], consent_fields: frozenset[str],
    session_id: str, agent_id: str, step_id: str,
) -> dict:
    """두 범위의 교집합에 있는 필드만으로 새 payload 를 조립한다. 입력은 건드리지 않는다.

    모르는 agent_id 는 범위가 비어 있으므로 전부 차단된다 — 허브가 무엇이 필요한지 모르는
    상대에게 사용자 정보를 넘기는 경로는 없다.
    """
    allowed = requires & consent_fields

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
            detail={"agent_id": agent_id, "step_id": step_id, "blocked_fields": sorted(blocked)},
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
