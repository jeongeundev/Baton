"""Baton 에이전트가 Agent Card로 광고하는 데이터 정책 확장."""

from a2a.types import AgentExtension
from google.protobuf.json_format import ParseDict

POLICY_EXTENSION_URI = "https://baton.dev/ext/data-policy/v1"
POLICY_EXTENSION_DESCRIPTION = "Baton 데이터 정책 — 스킬별 필수·선택 필드와 재공유 허용 범위"


def policy_extension(
    *,
    skills: dict[str, dict],
    shares: dict[str, dict] | None = None,
) -> AgentExtension:
    extension = AgentExtension(
        uri=POLICY_EXTENSION_URI,
        description=POLICY_EXTENSION_DESCRIPTION,
        required=False,
    )
    ParseDict({"skills": skills, "shares": shares or {}}, extension.params)
    return extension
