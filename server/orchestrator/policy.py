"""Agent Card의 Baton 데이터 정책 확장을 검증하고 조회한다."""

from dataclasses import dataclass

from a2a.extensions.common import find_extension_by_uri
from a2a.types import AgentCard
from google.protobuf.json_format import MessageToDict

from server.orchestrator import capabilities

POLICY_EXTENSION_URI = "https://baton.dev/ext/data-policy/v1"


@dataclass(frozen=True)
class SkillPolicy:
    capability_id: str
    requires: frozenset[str]
    optional: frozenset[str]
    purpose: str


@dataclass(frozen=True)
class Share:
    field: str
    to: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class AgentPolicy:
    skills: dict[str, SkillPolicy]
    shares: dict[str, Share]

    def requires(self, capability_id: str) -> frozenset[str]:
        policy = self.skills.get(capability_id)
        return policy.requires if policy else frozenset()

    def optional(self, capability_id: str) -> frozenset[str]:
        policy = self.skills.get(capability_id)
        return policy.optional if policy else frozenset()

    def declares(self, capability_id: str) -> bool:
        return capability_id in self.skills

    def may_share(self, field: str, *, to_capability: str) -> bool:
        share = self.shares.get(field)
        return share is not None and ("*" in share.to or to_capability in share.to)


class PolicyError(Exception):
    """code: policy_missing | policy_invalid | unknown_capability | field_out_of_vocab"""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def parse_card_policy(card: AgentCard) -> AgentPolicy:
    extension = find_extension_by_uri(card, POLICY_EXTENSION_URI)
    if extension is None:
        raise PolicyError("policy_missing", "Baton 데이터 정책 확장이 없다")

    raw = MessageToDict(extension.params)
    advertised = {skill.id for skill in card.skills if capabilities.is_known(skill.id)}
    return _parse(raw, advertised=advertised)


def to_json(policy: AgentPolicy) -> dict:
    return {
        "skills": {
            capability_id: {
                "requires": sorted(skill.requires),
                "optional": sorted(skill.optional),
                "purpose": skill.purpose,
            }
            for capability_id, skill in policy.skills.items()
        },
        "shares": {
            field: {"to": list(share.to), "reason": share.reason}
            for field, share in policy.shares.items()
        },
    }


def from_json(raw: dict) -> AgentPolicy:
    return _parse(raw)


def _parse(
    raw: object, *, advertised: set[str] | None = None
) -> AgentPolicy:
    if not isinstance(raw, dict) or not isinstance(raw.get("skills"), dict):
        raise PolicyError("policy_invalid", "정책 params.skills는 객체여야 한다")

    skills: dict[str, SkillPolicy] = {}
    for capability_id, value in raw["skills"].items():
        if not _is_skill_policy(value):
            raise PolicyError("policy_invalid", f"skill 정책 형식이 잘못됐다: {capability_id}")
    for capability_id, value in raw["skills"].items():
        if not capabilities.is_known(capability_id):
            raise PolicyError("unknown_capability", f"알 수 없는 capability다: {capability_id}")

        requires = frozenset(value["requires"])
        optional = frozenset(value["optional"])
        outside = capabilities.in_vocab(capability_id, requires | optional)
        if outside:
            raise PolicyError(
                "field_out_of_vocab",
                f"capability 어휘 밖 필드다: {capability_id}: {', '.join(sorted(outside))}",
            )
        if requires & optional:
            raise PolicyError(
                "policy_invalid", f"필수·선택 필드가 겹친다: {capability_id}"
            )
        skills[capability_id] = SkillPolicy(
            capability_id=capability_id,
            requires=requires,
            optional=optional,
            purpose=value["purpose"],
        )

    missing = (advertised or set()) - skills.keys()
    if missing:
        raise PolicyError(
            "policy_missing",
            f"광고한 capability의 정책 선언이 없다: {', '.join(sorted(missing))}",
        )

    raw_shares = raw.get("shares", {})
    if not isinstance(raw_shares, dict):
        raise PolicyError("policy_invalid", "정책 params.shares는 객체여야 한다")
    shares: dict[str, Share] = {}
    for field, value in raw_shares.items():
        if not _is_share(value):
            raise PolicyError("policy_invalid", f"공유 정책 형식이 잘못됐다: {field}")
        targets = tuple(value["to"])
        if not targets or any(
            target != "*" and not capabilities.is_known(target) for target in targets
        ):
            raise PolicyError("policy_invalid", f"공유 대상이 잘못됐다: {field}")
        shares[field] = Share(field=field, to=targets, reason=value["reason"])

    return AgentPolicy(skills=skills, shares=shares)


def _is_string_list(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _is_skill_policy(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"requires", "optional", "purpose"}
        and _is_string_list(value["requires"])
        and _is_string_list(value["optional"])
        and isinstance(value["purpose"], str)
    )


def _is_share(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"to", "reason"}
        and _is_string_list(value["to"])
        and isinstance(value["reason"], str)
    )
