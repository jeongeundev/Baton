"""라우팅 — 이 상황에 필요한 에이전트만 고르고, 고른 이유를 남긴다.

전체 브로드캐스트는 금지다 (CLAUDE.md). 등록된 에이전트 전부에게 사용자의 사정을 뿌리는
순간 "필요한 곳에만, 필요한 만큼"이라는 최소화 서사가 무너진다 — 위임은 여기서 고른
selected 에만 나간다.

선별은 LLM 이 아니라 플레이북이다. 어느 기관이 무슨 절차의 주체인지는 법이 정해 둔 것이라
매번 다시 판단할 여지가 없고(PROCESS.md), 선별 이유가 감사 로그와 동의 카드에 그대로
노출되는 이상 재현되지 않는 판단은 쓸 수 없다.

의존 선언(depends_on)은 여기 플레이북에 있고, 웨이브 계산과 값 중계는 dispatch 소관이다
(ADR-014).
"""

from dataclasses import dataclass

from server.orchestrator import audit, registry
from server.orchestrator.registry import RegisteredAgent


class RoutingError(Exception):
    """code: unknown_situation"""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class RoutingRule:
    agent_id: str
    skill_id: str
    reason: str
    depends_on: str | None = None  # 이 에이전트의 응답이 있어야 호출할 수 있다 (ADR-014)
    structured_only: bool = False  # 규칙 기반 에이전트 — 정형 payload 만 보낸다 (ADR-008)


# 이유 문구는 화면(착수 동의 카드)에 그대로 나간다 — 법적 근거를 포함해 쓴다
PLAYBOOKS: dict[str, tuple[RoutingRule, ...]] = {
    "fraud_emergency": (
        RoutingRule(
            agent_id="bank-a",
            skill_id="file_relief_claim",
            reason=(
                "피해금이 빠져나간 송금은행이자 피해구제 신청의 법정 접수처다"
                " (법 제3조제1항·제4조제1항)"
            ),
        ),
        RoutingRule(
            agent_id="fss-relief",
            skill_id="draft_relief_application",
            reason=(
                "피해구제 신청서(별지 제1호서식) 초안과 법정 시한을 제공한다 —"
                " 접수는 금융회사 소관이다 (법 제5·9·10조)"
            ),
        ),
        RoutingRule(
            agent_id="credit-guard",
            skill_id="register_identity_theft_block",
            reason="유출된 개인정보로 인한 추가 명의도용을 차단한다",
            structured_only=True,
        ),
        RoutingRule(
            agent_id="bank-b",
            skill_id="suspend_fraud_account",
            reason=(
                "사기이용계좌를 관리하는 입금은행이다. 요청 주체는 피해자가 아니라"
                " 송금은행이므로 은행A 접수번호를 받아 요청한다 (법 제3조제4항)"
            ),
            depends_on="bank-a",
        ),
    ),
}


@dataclass(frozen=True)
class Selection:
    agent_id: str
    skill_id: str
    reason: str
    depends_on: str | None
    structured_only: bool
    agent: RegisteredAgent


@dataclass(frozen=True)
class RoutingResult:
    situation: str
    selected: list[Selection]
    skipped: list[dict]


def select_agents(*, session_id: str, situation: str = "fraud_emergency") -> RoutingResult:
    """플레이북과 레지스트리를 대조해 위임 대상을 정한다. 제외된 것도 사유와 함께 남긴다."""
    rules = PLAYBOOKS.get(situation)
    if rules is None:
        raise RoutingError("unknown_situation", f"알 수 없는 상황이다: {situation}")

    selected: list[Selection] = []
    skipped: list[dict] = []

    for rule in rules:
        agent = registry.get_agent(rule.agent_id, session_id=session_id)
        if agent is None:
            skipped.append(_skip(rule, "not_registered", "레지스트리에 등록되지 않았다"))
            continue
        if rule.skill_id not in {skill["id"] for skill in agent.skills}:
            # 카드가 광고하지 않은 능력을 허브가 가정하면, 등록 검증을 통과한 카드가
            # 무의미해진다 (ADR-013)
            skipped.append(
                _skip(
                    rule,
                    "skill_not_declared",
                    f"Agent Card 가 {rule.skill_id} 를 광고하지 않는다",
                )
            )
            continue

        selected.append(
            Selection(
                agent_id=rule.agent_id,
                skill_id=rule.skill_id,
                reason=rule.reason,
                depends_on=rule.depends_on,
                structured_only=rule.structured_only,
                agent=agent,
            )
        )

    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.ROUTED,
        # 선별 이유 기록은 CLAUDE.md 의 요구다 — 무엇을 골랐는지만큼 무엇을 뺐는지도 남긴다
        detail={
            "situation": situation,
            "selected": [
                {
                    "agent_id": selection.agent_id,
                    "name": selection.agent.name,
                    "skill_id": selection.skill_id,
                    "reason": selection.reason,
                    "depends_on": selection.depends_on,
                }
                for selection in selected
            ],
            "skipped": skipped,
        },
    )
    return RoutingResult(situation=situation, selected=selected, skipped=skipped)


def _skip(rule: RoutingRule, code: str, reason: str) -> dict:
    return {
        "agent_id": rule.agent_id,
        "skill_id": rule.skill_id,
        "code": code,
        "reason": reason,
    }
