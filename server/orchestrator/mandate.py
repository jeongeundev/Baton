"""위임장 — 승인 ② (ADR-006: Scope·Audit·Reversal).

"위임장 없이 실행 없음"을 코드로 강제한다. 실행 직전에 verify_mandate 를 통과하지 못하면
그 행위는 일어나지 않는다. 우회 인자는 없다.

세 가지가 위임장을 위임장으로 만든다.
  Scope    범위(에이전트·행위) 밖의 실행은 거부된다. 행위는 skill_id 다 — 화면의 문구가 아니라
           실제로 호출될 스킬을 적어야 범위가 실행과 같은 것을 가리킨다.
  Audit    발급·철회·거부가 전부 감사 로그에 남는다.
  Reversal 만료가 있고, 그 전에도 언제든 철회할 수 있다.

서명은 표준 라이브러리 HMAC-SHA256 이다. JWT 라이브러리를 얹을 이유가 없다 — 발급자와
검증자가 같은 프로세스이고, 필요한 것은 "저장된 위임장이 발급된 그대로인가" 하나뿐이다.
서명이 id·session_id·scope·issued_at·expires_at 을 함께 덮으므로 DB 를 직접 열어 범위를
넓히거나 만료를 미루면 검증이 깨진다.

금액 한도 같은 조건 필드는 두지 않는다. 이 시나리오의 위임 행위는 "각 기관 신청서 제출까지"이고
금전 이동이 없다 (ADR-006 트레이드오프).
"""

import hmac
import json
import logging
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import uuid4

from server.orchestrator import audit
from server.orchestrator.db import connect, now

logger = logging.getLogger(__name__)

MANDATE_SECRET_ENV = "BATON_MANDATE_SECRET"
DEFAULT_TTL_MINUTES = 30

# 존재하지 않는 위임장에 대한 거부는 세션을 특정할 수 없다. 그래도 기록은 남긴다 —
# 검증이 실제로 돌았다는 증거가 사라지면 안 된다.
UNKNOWN_SESSION_ID = "unknown"


class MandateError(Exception):
    """위임장 검증이 막았다.

    code: not_found | bad_signature | expired | revoked | agent_out_of_scope | action_out_of_scope
    """

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


@dataclass(frozen=True)
class Mandate:
    id: str
    session_id: str
    scope: dict
    issued_at: str
    expires_at: str
    signature: str
    revoked_at: str | None


def issue_mandate(
    *,
    session_id: str,
    agent_ids: list[str],
    actions: list[str],
    ttl_minutes: int = DEFAULT_TTL_MINUTES,
) -> Mandate:
    """위임장을 발급한다. actions 는 실행될 skill_id 다."""
    issued_at = now()
    expires_at = (
        datetime.fromisoformat(issued_at) + timedelta(minutes=ttl_minutes)
    ).isoformat(timespec="seconds")

    mandate_id = str(uuid4())
    scope = {"agents": list(agent_ids), "actions": list(actions)}
    signature = _sign(
        id=mandate_id,
        session_id=session_id,
        scope=scope,
        issued_at=issued_at,
        expires_at=expires_at,
    )

    with connect() as conn:
        conn.execute(
            "INSERT INTO mandates (id, session_id, scope, issued_at, expires_at, signature,"
            " revoked_at) VALUES (?, ?, ?, ?, ?, ?, NULL)",
            (
                mandate_id,
                session_id,
                json.dumps(scope, ensure_ascii=False),
                issued_at,
                expires_at,
                signature,
            ),
        )

    audit.record(
        session_id=session_id,
        actor="user",  # 위임의 주체는 사용자다
        type=audit.MANDATE_ISSUED,
        detail={
            "mandate_id": mandate_id,
            "agents": scope["agents"],
            "actions": scope["actions"],
            "expires_at": expires_at,
        },
    )
    return Mandate(
        id=mandate_id,
        session_id=session_id,
        scope=scope,
        issued_at=issued_at,
        expires_at=expires_at,
        signature=signature,
        revoked_at=None,
    )


def verify_mandate(mandate_id: str, *, agent_id: str, action: str) -> Mandate:
    """이 에이전트에게 이 행위를 실행시켜도 되는지 확인한다. 통과하지 못하면 MandateError 다.

    서명을 범위·만료 검사보다 먼저 본다 — 저장된 값이 발급된 그대로인지 확인하기 전에는
    범위도 만료도 신뢰할 수 없다.
    """
    mandate = _get(mandate_id)
    if mandate is None:
        raise _deny(UNKNOWN_SESSION_ID, mandate_id, "not_found", "위임장을 찾을 수 없다")

    expected = _sign(
        id=mandate.id,
        session_id=mandate.session_id,
        scope=mandate.scope,
        issued_at=mandate.issued_at,
        expires_at=mandate.expires_at,
    )
    if not hmac.compare_digest(expected, mandate.signature):
        raise _deny(
            mandate.session_id, mandate_id, "bad_signature", "위임장이 발급된 그대로가 아니다"
        )

    if mandate.revoked_at is not None:
        raise _deny(mandate.session_id, mandate_id, "revoked", "철회된 위임장이다")

    if datetime.fromisoformat(mandate.expires_at) <= datetime.now().astimezone():
        raise _deny(mandate.session_id, mandate_id, "expired", "만료된 위임장이다")

    if agent_id not in mandate.scope.get("agents", []):
        raise _deny(
            mandate.session_id,
            mandate_id,
            "agent_out_of_scope",
            f"위임 범위에 없는 에이전트다: {agent_id}",
        )
    if action not in mandate.scope.get("actions", []):
        raise _deny(
            mandate.session_id,
            mandate_id,
            "action_out_of_scope",
            f"위임 범위에 없는 행위다: {action}",
        )
    return mandate


def revoke_mandate(mandate_id: str) -> Mandate:
    """위임장을 철회한다 (Reversal). 이미 철회된 위임장을 다시 철회해도 상태는 그대로다."""
    mandate = _get(mandate_id)
    if mandate is None:
        raise MandateError("not_found", f"위임장을 찾을 수 없다: {mandate_id}")
    if mandate.revoked_at is not None:
        return mandate

    revoked_at = now()
    with connect() as conn:
        conn.execute("UPDATE mandates SET revoked_at = ? WHERE id = ?", (revoked_at, mandate_id))

    audit.record(
        session_id=mandate.session_id,
        actor="user",
        type=audit.MANDATE_REVOKED,
        detail={"mandate_id": mandate_id, "agents": mandate.scope.get("agents", [])},
    )
    return Mandate(
        id=mandate.id,
        session_id=mandate.session_id,
        scope=mandate.scope,
        issued_at=mandate.issued_at,
        expires_at=mandate.expires_at,
        signature=mandate.signature,
        revoked_at=revoked_at,
    )


def _deny(session_id: str, mandate_id: str, code: str, message: str) -> MandateError:
    audit.record(
        session_id=session_id,
        actor="hub",  # 막은 주체는 허브다
        type=audit.MANDATE_REJECTED,
        detail={"mandate_id": mandate_id, "code": code},
    )
    return MandateError(code, message)


_fallback_secret: bytes | None = None


def _secret() -> bytes:
    """환경변수의 시크릿을 쓰고, 없으면 이 프로세스 수명 동안 쓸 값을 1회 만든다.

    시크릿이 없다고 기동을 실패시키지 않는다 — 위임장은 데모 세션 단위 데이터이고 만료도
    짧다. 대신 재기동하면 이전 위임장이 전부 무효가 된다는 사실을 경고로 남긴다.
    """
    configured = os.environ.get(MANDATE_SECRET_ENV)
    if configured:
        return configured.encode()

    global _fallback_secret
    if _fallback_secret is None:
        _fallback_secret = secrets.token_bytes(32)
        logger.warning(
            "%s 가 없어 임시 시크릿을 생성했다 — 재기동하면 기존 위임장의 서명이 깨진다",
            MANDATE_SECRET_ENV,
        )
    return _fallback_secret


def _sign(*, id: str, session_id: str, scope: dict, issued_at: str, expires_at: str) -> str:
    canonical = json.dumps(
        {
            "id": id,
            "session_id": session_id,
            "scope": scope,
            "issued_at": issued_at,
            "expires_at": expires_at,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hmac.new(_secret(), canonical.encode(), "sha256").hexdigest()


def _get(mandate_id: str) -> Mandate | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM mandates WHERE id = ?", (mandate_id,)).fetchone()
    if row is None:
        return None
    return Mandate(
        id=row["id"],
        session_id=row["session_id"],
        scope=json.loads(row["scope"]),
        issued_at=row["issued_at"],
        expires_at=row["expires_at"],
        signature=row["signature"],
        revoked_at=row["revoked_at"],
    )
