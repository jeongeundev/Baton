"""명의보호 — 명의도용 차단 등록 에이전트 (규칙 기반, ADR-008).

LLM 을 쓰지 않는다. 등록 절차가 정해진 항목을 정해진 형식으로 받아 정해진 효과를
돌려주는 일이라 판단이 끼어들 자리가 없고, 심사자가 직접 등록하는 이 에이전트가
규칙 기반이어야 "단순한 에이전트도 표준만 지키면 붙는다"가 증명되기 때문이다.

두 실재 창구를 하나로 묶은 데모용 가상 기관이다 — 금융감독원 개인정보 노출자
사고예방시스템(pd.fss.or.kr)과 한국정보통신진흥협회(KAIT) 명의도용방지서비스
(msafer.or.kr). 근거는 docs/PROCESS.md D 영역.
"""

import json
import re
from datetime import date, datetime, time
from pathlib import Path

from a2a.types import AgentSkill
from fastapi import FastAPI

from server.agents.common.app import create_agent_app
from server.agents.common.card import build_agent_card
from server.agents.common.executor import BatonAgentExecutor, NeedsInput, SkillPayloadError
from server.agents.common.policy import policy_extension

MOUNT_PATH = "/agents/credit-guard"
NAME = "명의보호 통합 창구 (데모용 가상 기관)"
DESCRIPTION = (
    "명의도용 차단을 한 번에 등록한다 — 금융감독원 개인정보 노출자 사고예방시스템"
    "(pd.fss.or.kr)과 한국정보통신진흥협회(KAIT) 명의도용방지서비스(msafer.or.kr) "
    "두 창구를 묶은 데모용 가상 기관이며, 규칙 기반으로 정형 질의만 처리한다"
)
REGISTRATION_PREFIX = "CGUARD"
NOTIFICATION_PURPOSE = (
    "차단 등록 결과와 해제 절차를 등기로 통지한다 — 이동전화 회선이 이미 도용됐을 수 있어 "
    "문자로만 통지할 수 없다"
)

_RULES = json.loads(
    (Path(__file__).parent / "data" / "identity_block_rules.json").read_text(encoding="utf-8")
)

# pd.fss.or.kr 유의사항에서 확인된 수집 항목 4종 — 이 넷이 등록 요청의 정형이다
REQUIRED_FIELDS = _RULES["required_fields"]

_BLOCK = _RULES["msafer"]["subscription_block"]

SKILLS = [
    AgentSkill(
        id="register_identity_theft_block",
        name="명의도용 차단 등록",
        description=(
            "개인정보 노출사실을 등록해 금융거래를 제한하고(금융감독원), "
            "이동전화 가입제한을 신청한다(KAIT)"
        ),
        tags=["identity", "block"],
    )
]

POLICY = policy_extension(
    skills={
        "register_identity_theft_block": {
            "requires": ["name", "resident_registration_number", "mobile_phone", "phone"],
            "optional": ["address"],
            "purpose": "명의도용 차단 등록 (금감원 개인정보 노출자 사고예방시스템 + KAIT M-Safer)",
        }
    },
    shares={
        "registration_number": {
            "to": ["*"],
            "reason": "차단 등록 사실은 본인과 관계 기관에 제시할 수 있다",
        }
    },
)


def _parse_hhmm(value: str) -> time:
    hour, minute = (int(part) for part in value.split(":"))
    return time(hour, minute)


BLOCK_OPEN_AT = _parse_hhmm(_BLOCK["service_open_at"])
BLOCK_CLOSE_AT = _parse_hhmm(_BLOCK["service_close_at"])


def is_block_service_open(now: time) -> bool:
    """M-Safer 가입제한 신청은 09:00~22:00 에만 받는다 (msafer.or.kr FAQ)."""
    return BLOCK_OPEN_AT <= now < BLOCK_CLOSE_AT


def _validate(payload: dict) -> None:
    """정형을 벗어난 요청은 추측해서 처리하지 않고 사유와 함께 거절한다 (ADR-008)."""
    problems = []
    for rule in REQUIRED_FIELDS:
        value = payload.get(rule["field"])
        if not value:
            problems.append(f"{rule['field']}({rule['label']}): 필수 항목이 빠졌다")
        elif not isinstance(value, str) or not re.fullmatch(rule["pattern"], value):
            problems.append(
                f"{rule['field']}({rule['label']}): 형식이 다르다 — 기대 형식 {rule['format_hint']}"
            )

    if problems:
        raise SkillPayloadError(
            "명의도용 차단 등록 요청이 정형을 벗어났다 — " + "; ".join(problems)
        )


def _mask_name(name: str) -> str:
    return name[0] + "*" * (len(name) - 2) + name[-1] if len(name) > 2 else name[0] + "*"


def _mask_rrn(rrn: str) -> str:
    """뒷자리는 성별 1자리만 남긴다 — 고유식별정보를 응답에 그대로 싣지 않는다."""
    return rrn[:8] + "*" * 6


def _mask_phone(number: str) -> str:
    head, _, tail = number.rpartition("-")
    prefix = head.split("-")[0]
    return f"{prefix}-****-{tail}"


def _mask_address(address: str) -> str:
    parts = address.split()
    return " ".join([*parts[:2], "***"]) if parts else "***"


class CreditGuardExecutor(BatonAgentExecutor):
    skill_ids = frozenset({skill.id for skill in SKILLS})

    def __init__(self) -> None:
        self._seq_date: date | None = None
        self._seq = 0

    def _issue_registration_number(self) -> str:
        """등록번호는 코드가 만든다 — 감사·환류의 대조 키다 (실제 제도에는 없는 데모 식별자)."""
        today = date.today()
        if today != self._seq_date:
            self._seq_date, self._seq = today, 0
        self._seq += 1
        return f"{REGISTRATION_PREFIX}-{today:%Y%m%d}-{self._seq:04d}"

    async def handle(
        self, skill_id: str, payload: dict, prior: dict | None = None
    ) -> dict | NeedsInput:
        merged = {**(prior or {}), **payload}
        if not merged.get("address"):
            return NeedsInput(fields=("address",), purpose=NOTIFICATION_PURPOSE)
        return self._register_identity_theft_block(merged)

    def _register_identity_theft_block(self, payload: dict) -> dict:
        _validate(payload)

        now = datetime.now().astimezone()
        block_open = is_block_service_open(now.time())

        return {
            "registered": True,
            "registration_number": self._issue_registration_number(),
            "registration_number_note": _RULES["registration_number_note"],
            "registered_at": now.isoformat(timespec="seconds"),
            "institution": _RULES["institution"],
            "applicant": {
                "name_masked": _mask_name(payload["name"]),
                "resident_registration_number_masked": _mask_rrn(
                    payload["resident_registration_number"]
                ),
                "mobile_phone_masked": _mask_phone(payload["mobile_phone"]),
                "phone_masked": _mask_phone(payload["phone"]),
            },
            "notification": {
                "method": "등기우편",
                "address_masked": _mask_address(payload["address"]),
                "reason": NOTIFICATION_PURPOSE,
            },
            "exposure_registration": _RULES["exposure_registration"],
            "msafer": {
                "operator": _RULES["msafer"]["operator"],
                "system": _RULES["msafer"]["system"],
                "channel": _RULES["msafer"]["channel"],
                "subscription_status_inquiry": _RULES["msafer"]["subscription_status_inquiry"],
                "subscription_block": {
                    **_BLOCK,
                    "available_now": block_open,
                    "applied": block_open,
                    "unavailable_reason": (
                        None
                        if block_open
                        else f"가입제한 신청은 {_BLOCK['service_hours']} 에만 이용할 수 있다"
                    ),
                },
            },
            "also_recommended": _RULES["also_recommended"],
            "demo_notice": _RULES["demo_notice"],
        }


EXECUTOR_CLASS = CreditGuardExecutor


def create_app(*, base_url: str) -> FastAPI:
    card = build_agent_card(
        name=NAME,
        description=DESCRIPTION,
        base_url=base_url,
        mount_path=MOUNT_PATH,
        skills=SKILLS,
        extensions=[POLICY],
    )
    return create_agent_app(card=card, executor=CreditGuardExecutor())
