"""에이전트 레지스트리 — 등록·검증·목록 (ADR-013).

누구나 등록하는 생태계에서는 보안이 곧 제품이다. 그래서 등록은 LLM 판단이 아니라 이 파일의
결정론적 검증을 통과해야만 성립한다 — 인증 기관 화이트리스트, 실제 HTTP 로 해석한 Agent Card,
그리고 카드가 광고한 URL 이 등록하려는 URL 과 같은 곳을 가리키는지의 확인이다.

url_mismatch 검증이 이 파일의 보안 핵심이다: 화이트리스트 host 에 카드만 올려두고 카드
안에서는 외부 URL 을 광고하는 바꿔치기를 막는다. 이것이 없으면 화이트리스트는 장식이 된다.

카드는 a2a-sdk 의 A2ACardResolver 로만 읽는다 (ADR-001) — 자체 파서를 쓰면 프로토콜을
쓴다는 주장이 코드에서 무너지고, 필드명이 SDK 버전과 어긋난다. 검증 실패는 예외가 아니라
사유 코드로 돌려준다: 기업 콘솔이 "왜 거부됐는지"를 그대로 보여줘야 등록 흐름 자체가
보안을 증명한다 (ADR-011).
"""

import json
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from a2a.client import A2ACardResolver
from a2a.client.errors import AgentCardResolutionError
from a2a.types import AgentCard
from a2a.utils.constants import (
    AGENT_CARD_WELL_KNOWN_PATH,
    PROTOCOL_VERSION_1_0,
    TransportProtocol,
)

from server.orchestrator import audit
from server.orchestrator.db import connect, now
from server.orchestrator.policy import (
    AgentPolicy,
    PolicyError,
    from_json as policy_from_json,
    parse_card_policy,
    to_json as policy_to_json,
)

# 인증 기관 화이트리스트 — 데모에서 인증된 기관은 이 4곳뿐이다.
# 실서비스라면 주최(금융보안원)의 심사·인증 목록이 들어갈 자리다.
ALLOWED_AGENT_PATHS: dict[str, str] = {  # 마운트 경로 → 인증 기관명
    "/agents/bank-a": "은행A",
    "/agents/bank-b": "은행B",
    "/agents/fss-relief": "금융감독원",
    "/agents/credit-guard": "명의보호(금감원 개인정보 노출자 사고예방시스템 + KAIT 명의도용방지서비스)",
    "/agents/card-a": "A카드",
    "/agents/card-a-loan": "A카드",
    "/agents/card-b": "B카드",
    "/agents/card-c": "C은행",
    "/agents/bank-c-deposit": "C은행",
    "/agents/bank-a-loan": "은행A",
    "/agents/bank-a-deposit": "은행A",
    "/agents/savings-d-loan": "D저축은행",
    "/agents/savings-d-deposit": "D저축은행",
}

# 같은 기관이 영역마다 다른 AI 를 등록한다 (A카드: 카드·대출 / C은행: 카드·예적금 /
# 은행A: 대출·예적금 + 사기 대응 실행). 한 영역은 여러 회사가 나눠 맡는다 — 취급 범위가
# 갈려야 같은 질문에 어느 곳은 "그 상품이 없다"고 답하고, 그 차이가 비교의 내용이 된다.
# 상담 요청이 어느 AI 로 갈지는 사용자가 목록에서 고르는 것이 아니라 capability 매칭이 정한다.
# seed 에 card-c 와 credit-guard 는 없다 — 심사자가 기업 콘솔에서 직접 등록해 "등록의 효과"를
# 눈으로 본다 (ADR-008·011). card-c 를 뺀 것은 대표 흐름이 상담이기 때문이다: 두 곳만 붙은
# 상태로 비교해 보고, C은행을 등록한 뒤 같은 질문이 세 곳으로 나가는 변화를 확인하게 한다.
# seed 도 register_agent 를 그대로 타므로 검증을 건너뛰는 경로는 없다.
SEED_AGENT_PATHS = (
    "/agents/bank-a",
    "/agents/bank-b",
    "/agents/fss-relief",
    "/agents/card-a",
    "/agents/card-b",
    "/agents/card-a-loan",
    "/agents/bank-a-loan",
    "/agents/savings-d-loan",
    "/agents/bank-c-deposit",
    "/agents/bank-a-deposit",
    "/agents/savings-d-deposit",
)
SEED_REGISTERED_BY = "seed"
SEED_SESSION_ID = "seed"

# 카드 URL 의 host 는 서버의 절대 주소에서 온다 (server/run.py 가 카드를 조립할 때 쓰는 값과
# 같다). run 모듈을 import 하지 않고 여기서 직접 읽는다 — 레지스트리는 에이전트 구현을 모른다.
BASE_URL_ENV = "BATON_BASE_URL"
DEFAULT_BASE_URL = "http://localhost:8000"


def allowed_hosts() -> frozenset[str]:
    """인증된 기관이 카드를 올려둘 수 있는 host. 실서비스 전환은 이 목록의 확장이다."""
    return frozenset({urlsplit(os.environ.get(BASE_URL_ENV, DEFAULT_BASE_URL)).netloc})


@dataclass(frozen=True, init=False)
class RegisteredAgent:
    id: str
    name: str
    card_url: str
    rpc_url: str  # 카드가 광고한 인터페이스 URL — 위임은 이 값으로만 나간다
    skills: list[dict]
    institution: str | None
    registered_at: str
    registered_by: str
    owner_session_id: str | None = None

    def __init__(
        self,
        *,
        id: str,
        name: str,
        card_url: str,
        rpc_url: str,
        skills: list[dict],
        institution: str | None,
        registered_at: str,
        registered_by: str,
        policy: AgentPolicy,
        owner_session_id: str | None = None,
    ) -> None:
        for key, value in {
            "id": id,
            "name": name,
            "card_url": card_url,
            "rpc_url": rpc_url,
            "skills": skills,
            "institution": institution,
            "registered_at": registered_at,
            "registered_by": registered_by,
            "owner_session_id": owner_session_id,
        }.items():
            object.__setattr__(self, key, value)
        object.__setattr__(self, "_policy", policy)

    @property
    def policy(self) -> AgentPolicy:
        return self._policy


@dataclass(frozen=True)
class RegistrationResult:
    accepted: bool
    agent: RegisteredAgent | None = None
    reason_code: str | None = None
    reason: str | None = None


async def register_agent(
    *,
    card_url: str,
    registered_by: str,
    session_id: str,
    http_client: httpx.AsyncClient,
) -> RegistrationResult:
    """Agent Card URL 하나를 검증해 등록한다. 실패하면 그 자리에서 사유 코드와 함께 거부한다."""
    base_url, host, path = _normalize(card_url)

    def reject(code: str, reason: str) -> RegistrationResult:
        # 거부도 반드시 기록한다 — 심사자가 미인증 URL 을 넣어본 사실이 감사 로그에 남아야
        # 검증이 실제로 돌았다는 것이 증명된다
        audit.record(
            session_id=session_id,
            actor="corp",
            type=audit.AGENT_REGISTRATION_REJECTED,
            detail={
                "card_url": card_url,
                "normalized_url": base_url,
                "registered_by": registered_by,
                "reason_code": code,
                "reason": reason,
            },
        )
        return RegistrationResult(accepted=False, reason_code=code, reason=reason)

    if host not in allowed_hosts():
        return reject("unlisted_host", f"인증 기관 목록에 없는 host 다: {host or '(없음)'}")
    if path not in ALLOWED_AGENT_PATHS:
        return reject("unlisted_path", f"인증 기관 목록에 없는 경로다: {path or '(없음)'}")

    try:
        # 실제 HTTP 로 카드를 해석한다 (ADR-001) — 같은 컨테이너에 있는 것은 배포 편의일 뿐이다
        card = await A2ACardResolver(http_client, base_url).get_agent_card()
    except AgentCardResolutionError as error:
        # 연결 실패·404·타임아웃뿐 아니라 JSON·스키마 오류도 여기로 온다. 어느 쪽이든 얻은
        # 것은 "카드가 없다"이고, 구체적인 내용은 reason 문자열이 콘솔로 그대로 전달한다.
        return reject("card_unreachable", f"Agent Card 를 가져오지 못했다: {error}")

    if not card.name.strip() or not card.skills:
        return reject("card_invalid", "Agent Card 에 이름이 없거나 스킬이 하나도 없다")

    if not card.supported_interfaces:
        return reject("protocol_unsupported", "Agent Card 가 인터페이스를 광고하지 않는다")
    interface = card.supported_interfaces[0]
    if interface.protocol_version != PROTOCOL_VERSION_1_0:
        return reject(
            "protocol_unsupported",
            f"A2A {PROTOCOL_VERSION_1_0} 이 아니다: {interface.protocol_version or '(없음)'}",
        )
    if interface.protocol_binding != TransportProtocol.JSONRPC.value:
        return reject(
            "protocol_unsupported",
            f"JSONRPC 바인딩이 아니다: {interface.protocol_binding or '(없음)'}",
        )

    advertised, _, _ = _normalize(interface.url)
    if advertised != base_url:
        return reject(
            "url_mismatch",
            f"카드가 광고한 URL 이 등록 URL 과 다르다: {interface.url or '(없음)'}",
        )

    try:
        policy = parse_card_policy(card)
    except PolicyError as error:
        return reject(error.code, str(error))

    agent_id = path.rsplit("/", 1)[-1]
    owner_session_id = None if registered_by == SEED_REGISTERED_BY else session_id
    if get_agent(agent_id, session_id=owner_session_id) is not None:
        return reject("duplicate", f"이미 등록된 에이전트다: {agent_id}")

    agent = RegisteredAgent(
        id=agent_id,
        name=card.name,
        card_url=f"{base_url}{AGENT_CARD_WELL_KNOWN_PATH}",
        # 레지스트리가 아는 통신 주소는 이 URL 하나다 — 실서비스 전환은 이 값의 교체다 (ADR-007)
        rpc_url=interface.url,
        skills=_skills(card),
        policy=policy,
        institution=ALLOWED_AGENT_PATHS[path],
        registered_at=now(),
        registered_by=registered_by,
        owner_session_id=owner_session_id,
    )
    _insert(agent)

    audit.record(
        session_id=session_id,
        actor="corp",
        type=audit.AGENT_REGISTERED,
        detail={
            "agent_id": agent.id,
            "name": agent.name,
            "institution": agent.institution,
            "card_url": agent.card_url,
            "rpc_url": agent.rpc_url,
            "skills": [skill["id"] for skill in agent.skills],
            "registered_by": agent.registered_by,
        },
    )
    return RegistrationResult(accepted=True, agent=agent)


def prune_stale_registrations() -> list[str]:
    """capability 어휘에 없는 능력을 선언한 등록을 지운다.

    어휘가 바뀌면 그때 통과한 정책은 더 이상 심사를 통과한 상태가 아니다. 남겨 두면 조회
    시점에 터지므로 등록을 무르고 다시 받는다 — seed 는 곧바로 재등록되고, 기관이 올린
    등록은 콘솔에서 다시 하면 된다. 조용히 살려 두는 것보다 다시 검증받는 편이 맞다.
    """
    from server.orchestrator import capabilities

    with connect() as conn:
        rows = conn.execute("SELECT id, policy FROM agents").fetchall()
        stale = [
            row["id"]
            for row in rows
            if not all(
                capabilities.is_known(capability_id)
                for capability_id in json.loads(row["policy"]).get("skills", {})
            )
        ]
        for agent_id in stale:
            conn.execute("DELETE FROM agents WHERE id = ?", (agent_id,))
    return stale


async def seed_registry(
    *, base_url: str, http_client: httpx.AsyncClient
) -> list[RegistrationResult]:
    """데모 시작 상태를 만든다 — seed 목록의 기관만 등록된 채로 출발한다."""
    prune_stale_registrations()
    return [
        await register_agent(
            card_url=f"{base_url.rstrip('/')}{path}",
            registered_by=SEED_REGISTERED_BY,
            session_id=SEED_SESSION_ID,
            http_client=http_client,
        )
        for path in SEED_AGENT_PATHS
    ]


def list_agents(*, session_id: str | None = None) -> list[RegisteredAgent]:
    """등록 목록 — 기업 콘솔의 현황과 착수 동의 카드의 표시에 쓴다.

    이 목록은 위임 대상이 아니다. 위임은 routing.select_agents 가 고른 것에만 나간다
    (브로드캐스트 금지, CLAUDE.md). 세션을 생략하면 전역 seed 만 반환한다. 호출자가
    세션을 명시하지 않은 채 다른 심사자의 등록을 보는 것보다 안전한 기본값이다.
    """
    with connect() as conn:
        if session_id is None:
            rows = conn.execute(
                "SELECT * FROM agents WHERE owner_session_id IS NULL ORDER BY registered_at, id"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM agents WHERE owner_session_id IS NULL OR owner_session_id = ?"
                " ORDER BY registered_at, id",
                (session_id,),
            ).fetchall()
    return [_to_agent(row) for row in rows]


def get_agent(agent_id: str, *, session_id: str | None = None) -> RegisteredAgent | None:
    """세션을 생략하면 전역 seed 만 조회하고, 지정하면 전역 + 해당 세션 소유를 조회한다."""
    with connect() as conn:
        if session_id is None:
            row = conn.execute(
                "SELECT * FROM agents WHERE id = ? AND owner_session_id IS NULL", (agent_id,)
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM agents WHERE id = ?"
                " AND (owner_session_id IS NULL OR owner_session_id = ?)"
                " ORDER BY owner_session_id IS NULL LIMIT 1",
                (agent_id, session_id),
            ).fetchone()
    return _to_agent(row) if row is not None else None


def find_by_capability(
    capability_id: str,
    *,
    session_id: str | None = None,
    institution: str | None = None,
) -> list[RegisteredAgent]:
    """광고와 정책 선언이 일치하는 등록 기관만 capability 후보로 돌려준다."""
    from server.orchestrator import capabilities

    if not capabilities.is_known(capability_id):
        return []

    clauses = [
        "owner_session_id IS NULL"
        if session_id is None
        else "(owner_session_id IS NULL OR owner_session_id = ?)"
    ]
    params: list[str] = [] if session_id is None else [session_id]
    if institution is not None:
        clauses.append("institution = ?")
        params.append(institution)
    with connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM agents WHERE {' AND '.join(clauses)} ORDER BY registered_at, id",
            params,
        ).fetchall()

    agents = [_to_agent(row) for row in rows]
    return [
        agent
        for agent in agents
        if capability_id in {skill["id"] for skill in agent.skills}
        and agent.policy.declares(capability_id)
    ]


def _normalize(card_url: str) -> tuple[str, str, str]:
    """입력을 (베이스 URL, host, 경로)로 정규화한다.

    카드 전체 URL(`.../.well-known/agent-card.json`)과 끝 슬래시를 모두 흡수한다 —
    기업 콘솔에 어느 쪽을 붙여넣어도 같은 등록이 되어야 한다.
    """
    parts = urlsplit(card_url.strip())
    path = parts.path
    if path.endswith(AGENT_CARD_WELL_KNOWN_PATH):
        path = path[: -len(AGENT_CARD_WELL_KNOWN_PATH)]
    path = path.rstrip("/")
    return f"{parts.scheme}://{parts.netloc}{path}", parts.netloc, path


def _skills(card: AgentCard) -> list[dict]:
    """카드가 광고한 스킬을 그대로 보관한다 — routing 이 없는 능력을 가정하지 않게 하는 근거다."""
    return [
        {
            "id": skill.id,
            "name": skill.name,
            "description": skill.description,
            "tags": list(skill.tags),
        }
        for skill in card.skills
    ]


def _insert(agent: RegisteredAgent) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO agents (id, name, card_url, rpc_url, skills, policy, institution,"
            " registered_at, registered_by, owner_session_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                agent.id,
                agent.name,
                agent.card_url,
                agent.rpc_url,
                json.dumps(agent.skills, ensure_ascii=False),
                json.dumps(policy_to_json(agent.policy), ensure_ascii=False),
                agent.institution,
                agent.registered_at,
                agent.registered_by,
                agent.owner_session_id,
            ),
        )


def _to_agent(row) -> RegisteredAgent:
    return RegisteredAgent(
        id=row["id"],
        name=row["name"],
        card_url=row["card_url"],
        rpc_url=row["rpc_url"],
        skills=json.loads(row["skills"]),
        policy=policy_from_json(json.loads(row["policy"])),
        institution=row["institution"],
        registered_at=row["registered_at"],
        registered_by=row["registered_by"],
        owner_session_id=row["owner_session_id"],
    )
