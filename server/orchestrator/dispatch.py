"""웨이브 병렬 위임 + 허브 중계 — task 1 의 여섯 조각이 여기서 하나로 묶인다 (ADR-014·009).

동시에 할 수 있는 것은 전부 동시에 하고, 법이 정한 의존만 바통처럼 잇는다. 웨이브 안은 반드시
asyncio.gather 이며 대기는 웨이브 사이에만 있다 — 순차로 돌리는 순간 "여러 기관 절차의 병렬
실행"이라는 이 제품의 유일한 구조적 차별점이 코드에서 부정된다.

의존이 하나 있다: 입금은행에 지급정지를 요청하는 주체는 피해자가 아니라 송금은행이다
(법 제3조제4항, PROCESS.md B 영역). 그래서 은행B 호출은 은행A 의 접수번호와 사기계좌를 받아야 성립하고,
그 값을 옮기는 것은 여기 있는 고정 매핑(build_bank_b_payload)이다. 은행A 응답에서 읽는 것은
미리 정한 키뿐이며, 응답의 자유 텍스트(downstream_request 서술 등)는 화면·감사용 데이터일 뿐
다음 행동을 지시하지 못한다 (CLAUDE.md CRITICAL).

응답을 읽다 실패해도 위임 전체를 중단시키지 않는다. a2a_client 가 전송 실패를 예외로 올리지
않는 것과 같은 이유다 — 한 기관의 응답이 나머지 기관의 접수를 멈추면 골든타임 서사가 무너지고,
응답 내용이 허브의 실행 경로를 좌우하게 된다. 실패는 그 위임 하나만 FAILED 로 닫고 감사에
남긴다. 삼키지는 않는다: 감사 로그에 남지 않는 실패는 없다 (ADR-005).

위임 대상은 인자로 받은 selections 뿐이다 — 레지스트리 전체 목록을 훑는 경로는 없다
(브로드캐스트 금지). 위임 1건마다 동의(승인 ①)·위임장(승인 ②)·최소화 필터를 순서대로 통과해야
하고, 어느 하나라도 막으면 요청은 나가지 않는다 (ADR-006).
"""

import asyncio
from dataclasses import dataclass
from datetime import date

import httpx

from server.orchestrator import a2a_client, audit, consent, mandate, minimize, registry, work
from server.orchestrator.a2a_client import AgentReply
from server.orchestrator.consent import ConsentError
from server.orchestrator.mandate import MandateError
from server.orchestrator.routing import Selection
from server.orchestrator.work import Work, WorkKind, WorkStatus

# 응답에서 접수번호를 꺼낼 키 — 코드가 정한다. 여기 없는 에이전트는 접수하지 않는다
# (금감원은 초안과 시한만 준다 — 접수는 금융회사 소관이다, PROCESS.md C 영역).
RECEIPT_KEYS: dict[str, str] = {
    "bank-a": "receipt_number",
    "bank-b": "receipt_number",
    "credit-guard": "registration_number",
}

RESULT_TYPES: dict[str, str] = {
    "bank-a": "filing",
    "bank-b": "filing",
    "fss-relief": "draft_received",
    "credit-guard": "registration",
}

# 유일한 중계 구간 (ADR-014). 기관명은 레지스트리에서 읽는다 — 허브가 지어내면 사실 위조다.
RELAY_SOURCE = "bank-a"
RELAY_TARGET = "bank-b"
RELAYED_FIELDS = [
    "requester_institution",
    "requester_receipt_number",
    "target_account.bank",
    "target_account.account_number",
]

# 은행A 가 접수하면 그 신청일에서 T1(서면 서류 제출 3영업일)이 시작된다.
# 일수는 우리 DEADLINE_SPECS 가 단일 진실이고, 응답의 days 는 읽지 않는다.
DEADLINE_SOURCE = "bank-a"
DEADLINE_SPEC_ID = "T1"

UNMET_DEPENDENCY = "unmet_dependency"
RELAY_SOURCE_FAILED = "relay_source_failed"
FRAUD_ACCOUNT_UNKNOWN = "fraud_account_unknown"
STRUCTURED_PAYLOAD_INVALID = "structured_payload_invalid"
NOT_ACCEPTED = "not_accepted"
INTERNAL_ERROR = "internal_error"


@dataclass(frozen=True)
class DispatchOutcome:
    replies: list[AgentReply]
    works: list[Work]
    receipts: dict[str, str]
    skipped: list[dict]


def build_waves(selections: list[Selection]) -> tuple[list[list[Selection]], list[dict]]:
    """의존 선언으로 웨이브를 나눈다. 의존이 없는 것은 전부 웨이브 0 이다.

    의존 대상이 선별되지 않았으면(예: 은행A 미등록) 그 항목은 실행하지 않고 사유로 남긴다 —
    요청 주체 없이 입금은행에 요청하면 절차가 성립하지 않는다.

    Raises:
        ValueError: 의존이 순환할 때. 플레이북의 선언 오류이므로 조용히 넘기지 않는다.
    """
    by_id = {selection.agent_id: selection for selection in selections}
    levels: dict[str, int] = {}
    skipped: list[dict] = []
    unresolved = list(selections)

    while unresolved:
        remaining: list[Selection] = []
        for selection in unresolved:
            depends_on = selection.depends_on
            if depends_on is None:
                levels[selection.agent_id] = 0
            elif depends_on in levels:
                levels[selection.agent_id] = levels[depends_on] + 1
            elif depends_on not in by_id or _is_skipped(skipped, depends_on):
                # 의존 대상이 없거나 그 자신이 실행되지 않는다 — 연쇄로 함께 빠진다
                skipped.append(_skip(selection, UNMET_DEPENDENCY, f"{depends_on} 이 선별되지 않았다"))
            else:
                remaining.append(selection)

        if len(remaining) == len(unresolved):
            raise ValueError(
                "의존이 순환한다: " + ", ".join(item.agent_id for item in remaining)
            )
        unresolved = remaining

    waves: list[list[Selection]] = [[] for _ in range(max(levels.values(), default=-1) + 1)]
    for selection in selections:  # 웨이브 안의 순서는 선별 순서 그대로다 (화면 표시 순서)
        if selection.agent_id in levels:
            waves[levels[selection.agent_id]].append(selection)
    return waves, skipped


def build_bank_b_payload(
    *, base_payload: dict, bank_a_reply: AgentReply, bank_a_institution: str
) -> dict | None:
    """은행A 응답의 고정 키에서 요청 주체와 사기계좌를 옮긴다.

    별지 제2호서식의 요청 주체는 송금은행이다. 기관명은 응답이 아니라 레지스트리에서 오고
    (응답이 자기 이름을 사칭할 수 있다), 접수번호와 사기계좌만 응답에서 읽는다.
    대상 계좌를 안전하게 읽지 못하면 허브가 값을 지어내지 않고 None 을 돌려 중계를 막는다.
    """
    receipt_number = _accepted_receipt(bank_a_reply)
    if receipt_number is None:
        return None

    fraud_account = bank_a_reply.data.get("fraud_account")
    if not isinstance(fraud_account, dict) or fraud_account.get("matched") is not True:
        return None
    bank = fraud_account.get("bank")
    account_number = fraud_account.get("account_number")
    if not isinstance(bank, str) or not bank or not isinstance(account_number, str) or not account_number:
        return None

    return {
        **base_payload,
        "requester_institution": bank_a_institution,
        "requester_receipt_number": receipt_number,
        "target_account": {"bank": bank, "account_number": account_number},
    }


async def dispatch_all(
    *,
    session_id: str,
    selections: list[Selection],
    payloads: dict[str, dict],
    mandate_id: str,
    http_client: httpx.AsyncClient,
) -> DispatchOutcome:
    """선별된 에이전트에만 위임한다. 웨이브 안은 동시, 대기는 웨이브 사이에만 있다."""
    waves, skipped = build_waves(selections)

    replies: list[AgentReply] = []
    works: list[Work] = []
    receipts: dict[str, str] = {}
    replied: dict[str, AgentReply] = {}

    for index, wave in enumerate(waves):
        # 여기가 이 파일의 핵심이다 — 웨이브 안은 반드시 동시 실행이다 (ADR-009·014).
        # return_exceptions 는 _delegate 의 격리가 뚫린 경우의 마지막 그물이다 — 예외가
        # 여기서 올라가면 이미 접수된 나머지 기관의 결과가 호출자에게 닿지 못한다.
        results = await asyncio.gather(
            *(
                _delegate(
                    session_id=session_id,
                    selection=selection,
                    base_payload=payloads.get(selection.agent_id, {}),
                    mandate_id=mandate_id,
                    http_client=http_client,
                    wave=index,
                    replied=replied,
                )
                for selection in wave
            ),
            return_exceptions=True,
        )

        for selection, result in zip(wave, results, strict=True):
            if isinstance(result, BaseException):
                # _delegate 가 Work 를 닫고 다시 올린 예외(취소)다 — 기록도 남긴다 (ADR-005)
                audit.record(
                    session_id=session_id,
                    actor="hub",
                    type=audit.DELEGATION_FAILED,
                    detail=_crash_detail(selection, result),
                )
                continue

            works.extend(result.works)
            if result.reply is not None:
                replies.append(_public_reply(result.reply))
                replied[result.reply.agent_id] = result.reply
            if result.receipt_number is not None:
                receipts[result.agent_id] = result.receipt_number

    return DispatchOutcome(replies=replies, works=works, receipts=receipts, skipped=skipped)


@dataclass(frozen=True)
class _Delegated:
    agent_id: str
    works: list[Work]
    reply: AgentReply | None
    receipt_number: str | None


async def _delegate(
    *,
    session_id: str,
    selection: Selection,
    base_payload: dict,
    mandate_id: str,
    http_client: httpx.AsyncClient,
    wave: int,
    replied: dict[str, AgentReply],
) -> _Delegated:
    """위임 1건의 격리 껍데기. 예상 못 한 예외는 이 위임 하나만 실패로 닫고 웨이브는 계속 간다."""
    opened: list[Work] = []
    try:
        return await _run_delegation(
            session_id=session_id,
            selection=selection,
            base_payload=base_payload,
            mandate_id=mandate_id,
            http_client=http_client,
            wave=wave,
            replied=replied,
            opened=opened,
        )
    except BaseException as error:  # 넓게 잡되 삼키지는 않는다 — 아래에서 닫고 기록한다
        # BaseException 까지 잡는 이유는 하나다 — 여기서 놓치면 이미 연 Work 가 진행 중인 채로
        # 남아 보드가 영원히 거짓을 말한다. 취소만은 닫은 뒤 다시 올린다.
        delegated = _crashed(
            session_id=session_id, selection=selection, wave=wave, opened=opened, error=error
        )
        if isinstance(error, asyncio.CancelledError):
            raise
        return delegated


async def _run_delegation(
    *,
    session_id: str,
    selection: Selection,
    base_payload: dict,
    mandate_id: str,
    http_client: httpx.AsyncClient,
    wave: int,
    replied: dict[str, AgentReply],
    opened: list[Work],
) -> _Delegated:
    """위임 1건. 게이트에서 막히면 요청을 보내지 않고 Work 를 실패로 남긴다.

    연 Work 는 opened 에 담는다 — 도중에 죽어도 격리 껍데기가 그 Work 를 실패로 닫아야 한다.
    """
    agent_id = selection.agent_id
    skill_id = selection.skill_id

    source_reply = replied.get(selection.depends_on) if selection.depends_on else None
    if selection.depends_on is not None and (
        source_reply is None or _accepted_receipt(source_reply) is None
    ):
        return _blocked(
            session_id=session_id,
            selection=selection,
            wave=wave,
            code=RELAY_SOURCE_FAILED,
            message=f"{selection.depends_on} 이 접수하지 않아 요청 주체를 확인할 수 없다",
        )

    try:
        granted = consent.require_consent(session_id=session_id, agent_id=agent_id)
        mandate.verify_mandate(
            mandate_id, session_id=session_id, agent_id=agent_id, action=skill_id
        )
    except (ConsentError, MandateError) as error:
        return _blocked(
            session_id=session_id,
            selection=selection,
            wave=wave,
            code=error.code,
            message=str(error),
        )

    payload = base_payload
    if source_reply is not None:
        payload = build_bank_b_payload(
            base_payload=base_payload,
            bank_a_reply=source_reply,
            # 기관명은 레지스트리가 등록 시 화이트리스트에서 확정한 값이다 (ADR-013)
            bank_a_institution=registry.get_agent(selection.depends_on).institution,
        )
        if payload is None:
            return _blocked(
                session_id=session_id,
                selection=selection,
                wave=wave,
                code=FRAUD_ACCOUNT_UNKNOWN,
                message="은행A가 피해 이체의 사기계좌를 특정하지 못해 지급정지 요청을 만들 수 없다",
            )

    filtered = minimize.filter_payload(
        payload, agent_id=agent_id, session_id=session_id, consent_scope=granted.scope
    )
    if selection.structured_only and not _structured_payload_is_valid(
        payload=payload,
        filtered=filtered,
        agent_id=agent_id,
        consent_scope=granted.scope,
    ):
        return _blocked(
            session_id=session_id,
            selection=selection,
            wave=wave,
            code=STRUCTURED_PAYLOAD_INVALID,
            message="규칙 기반 에이전트에는 스칼라 잎 값으로만 구성된 정형 payload를 보낼 수 있다",
        )

    delegation = _open_work(session_id=session_id, selection=selection, wave=wave)
    opened.append(delegation)
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DELEGATION_STARTED,
        # 값이 아니라 경로만 남긴다 — "누가 내 어떤 정보를 받았는지"의 답이 여기서 나온다
        detail={
            "agent_id": agent_id,
            "skill_id": skill_id,
            "reason": selection.reason,
            "wave": wave,
            "fields": sorted(path for path, _ in minimize.leaves(filtered)),
        },
        work_id=delegation.id,
    )

    if source_reply is not None:
        # 중계 직전 — 화면의 "은행A 접수번호 수신 후 출발" 표시가 이 이벤트에서 나온다
        audit.record(
            session_id=session_id,
            actor="hub",
            type=audit.RELAY_STARTED,
            detail={
                "from": selection.depends_on,
                "to": agent_id,
                "carried": RELAYED_FIELDS,
                "receipt_number": _accepted_receipt(source_reply),
            },
            work_id=delegation.id,
        )

    reply = await a2a_client.send_skill_request(
        agent=selection.agent, skill_id=skill_id, payload=filtered, http_client=http_client
    )

    receipt_number = _receipt_number(reply)
    # 접수번호가 없거나, 에이전트 자신이 접수하지 않았다고 말하면 접수된 것이 아니다.
    # 두 값이 어긋나면(accepted=false 인데 접수번호가 있으면) 접수하지 않은 쪽을 믿는다 —
    # 보드가 사실을 말해야 하고, 중계만 막고 끝내면 화면에는 거짓이 남는다.
    if (
        reply.status != a2a_client.OK
        or reply.data.get("accepted") is False
        or (agent_id in RECEIPT_KEYS and receipt_number is None)
    ):
        failure = _failure(reply)
        failed = work.transition(
            delegation.id,
            WorkStatus.FAILED,
            detail_patch={**failure, "elapsed_ms": reply.elapsed_ms},
        )
        audit.record(
            session_id=session_id,
            actor="hub",
            type=audit.DELEGATION_FAILED,
            detail={"agent_id": agent_id, "skill_id": skill_id, **failure},
            work_id=delegation.id,
        )
        return _Delegated(agent_id=agent_id, works=[failed], reply=reply, receipt_number=None)

    filed = work.transition(
        delegation.id,
        WorkStatus.FILED,
        detail_patch={
            "receipt_number": receipt_number,
            "elapsed_ms": reply.elapsed_ms,
            # 상태 기계는 공통 FILED 로 닫되, 법정 접수기관이 아닌 금감원은 화면에서
            # "접수됨"으로 읽히지 않게 결과의 의미를 별도로 남긴다.
            "result_type": RESULT_TYPES[agent_id],
        },
    )
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DELEGATION_SUCCEEDED,
        detail={
            "agent_id": agent_id,
            "skill_id": skill_id,
            "receipt_number": receipt_number,
            "elapsed_ms": reply.elapsed_ms,
        },
        work_id=filed.id,
    )

    works = [filed]
    if agent_id == DEADLINE_SOURCE:
        deadline = _create_deadline_work(session_id=session_id, reply=reply)
        if deadline is not None:  # 기산일을 읽지 못하면 시한 Work 는 없다 (사유는 감사에 있다)
            works.append(deadline)
    return _Delegated(agent_id=agent_id, works=works, reply=reply, receipt_number=receipt_number)


def _crashed(
    *,
    session_id: str,
    selection: Selection,
    wave: int,
    opened: list[Work],
    error: BaseException,
) -> _Delegated:
    """예상 못 한 예외 — 이 위임만 실패로 닫는다. 나머지 웨이브는 이 함수 밖에서 계속 간다."""
    # Work 를 열기 전에 죽었다면 여기서 연다 — 실패한 위임도 보드에 보여야 한다
    delegation = (
        opened[0] if opened else _open_work(session_id=session_id, selection=selection, wave=wave)
    )
    detail = _crash_detail(selection, error)
    failed = work.transition(
        delegation.id,
        WorkStatus.FAILED,
        detail_patch={"code": detail["code"], "message": detail["message"]},
    )
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DELEGATION_FAILED,
        detail=detail,
        work_id=failed.id,
    )
    return _Delegated(agent_id=selection.agent_id, works=[failed], reply=None, receipt_number=None)


def _crash_detail(selection: Selection, error: BaseException) -> dict:
    """예외는 사유 코드 하나로 정규화한다 — 예외 종류가 허브의 다음 행동을 가르지 않는다."""
    return {
        "agent_id": selection.agent_id,
        "skill_id": selection.skill_id,
        "code": INTERNAL_ERROR,
        "message": f"{type(error).__name__}: {error}",
    }


def _blocked(
    *, session_id: str, selection: Selection, wave: int, code: str, message: str
) -> _Delegated:
    """요청을 보내지 않고 실패로 닫는다. Work 는 남긴다 — 막힌 사실이 보드에 보여야 한다."""
    delegation = _open_work(session_id=session_id, selection=selection, wave=wave)
    failed = work.transition(
        delegation.id, WorkStatus.FAILED, detail_patch={"code": code, "message": message}
    )
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DELEGATION_FAILED,
        detail={
            "agent_id": selection.agent_id,
            "skill_id": selection.skill_id,
            "code": code,
            "message": message,
        },
        work_id=failed.id,
    )
    return _Delegated(agent_id=selection.agent_id, works=[failed], reply=None, receipt_number=None)


def _open_work(*, session_id: str, selection: Selection, wave: int) -> Work:
    """위임 1건의 Work 를 연다. 게이트에 막힌 위임도 이 Work 를 갖는다 — 막힌 사실도 보드의 일부다."""
    return work.create_work(
        session_id=session_id,
        kind=WorkKind.DELEGATION,
        title=f"{selection.agent.name} — {_skill_name(selection)}",
        status=WorkStatus.IN_PROGRESS,
        agent_id=selection.agent_id,
        detail={"skill_id": selection.skill_id, "reason": selection.reason, "wave": wave},
    )


def _create_deadline_work(*, session_id: str, reply: AgentReply) -> Work | None:
    """T1 시한 Work. 응답에서 읽는 것은 기산일 하나이고, 일수는 DEADLINE_SPECS 에서 온다.

    기산일을 읽지 못하거나 그것으로 시한을 계산할 수 없으면 시한 Work 없이 그 사실만 남긴다.
    예외를 올리면 응답 한 필드가
    나머지 기관의 접수까지 되돌리게 된다 — 응답은 데이터이지 실행 경로가 아니다.
    """
    basis = _basis_date(reply)
    if basis is not None:
        try:
            return work.create_deadline_work(
                session_id=session_id,
                spec_id=DEADLINE_SPEC_ID,
                basis_date=basis,
                detail_extra={"source_agent_id": reply.agent_id},
            )
        except OverflowError:
            # 읽히기는 했으나 그것으로 시한을 계산할 수 없는 기산일이다 (예: 9999-12-31).
            # 파싱만 막으면 남는 구멍이므로, 아래에서 같은 사유로 남기고 넘어간다.
            pass

    # 조용히 사라지면 사용자는 3영업일 법정 시한을 못 본 채 넘어간다 (PROCESS.md T1)
    audit.record(
        session_id=session_id,
        actor="hub",
        type=audit.DEADLINE_BASIS_UNREADABLE,
        detail={
            "agent_id": reply.agent_id,
            "spec_id": DEADLINE_SPEC_ID,
            "message": "응답의 기산일로 시한 Work 를 만들지 못했다",
        },
    )
    return None


def _basis_date(reply: AgentReply) -> date | None:
    """기산일을 읽는다 — 후보는 written_submission.basis_date, 없으면 received_at 뿐이다."""
    submission = reply.data.get("written_submission")
    raw = submission.get("basis_date") if isinstance(submission, dict) else None
    if not isinstance(raw, str) or not raw:
        raw = reply.data.get("received_at")
    if not isinstance(raw, str):
        return None

    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _accepted_receipt(reply: AgentReply) -> str | None:
    """중계의 첫 전제 — 은행A 가 실제로 접수했고 접수번호가 있는가."""
    if reply.status != a2a_client.OK or reply.data.get("accepted") is not True:
        return None
    return _receipt_number(reply)


def _receipt_number(reply: AgentReply) -> str | None:
    key = RECEIPT_KEYS.get(reply.agent_id)
    number = reply.data.get(key) if key else None
    return number if isinstance(number, str) and number else None


def _failure(reply: AgentReply) -> dict:
    """실패 사유는 봉투가 정한 code·message 만 옮긴다 (agents/common/executor.py 의 failed()).

    에이전트의 업무 데이터(rejected_reason·missing_fields 등)는 여기서 읽지 않는다 — 화면에
    필요하면 replies 의 원본을 쓰면 되고, 허브의 판단에는 어떤 경우에도 쓰이지 않는다.
    """
    code = reply.data.get("code")
    message = reply.data.get("message")
    return {
        "code": code if isinstance(code, str) and code else NOT_ACCEPTED,
        "message": message if isinstance(message, str) else "",
    }


def _structured_payload_is_valid(
    *, payload: dict, filtered: dict, agent_id: str, consent_scope: dict
) -> bool:
    """실제 전송 후보에 비스칼라가 없고, 최소화된 payload가 JSON 스칼라인지 확인한다."""
    allowed = minimize.AGENT_FIELD_SCOPES.get(agent_id, frozenset()) & frozenset(
        consent_scope.get("fields", {}).get(agent_id, ())
    )
    return all(
        path not in allowed or _is_scalar(value) for path, value in minimize.leaves(payload)
    ) and all(_is_scalar(value) for _, value in minimize.leaves(filtered))


def _is_scalar(value: object) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _public_reply(reply: AgentReply) -> AgentReply:
    """사기계좌 번호는 은행B 중계에만 쓰고 외부 결과에서는 제거한다."""
    return AgentReply(
        agent_id=reply.agent_id,
        skill_id=reply.skill_id,
        status=reply.status,
        data=_without_fraud_account_number(reply.data),
        elapsed_ms=reply.elapsed_ms,
    )


def _without_fraud_account_number(value: object, *, inside_fraud_account: bool = False):
    if isinstance(value, dict):
        return {
            key: _without_fraud_account_number(
                item, inside_fraud_account=inside_fraud_account or key == "fraud_account"
            )
            for key, item in value.items()
            if not (inside_fraud_account and key == "account_number")
        }
    if isinstance(value, list):
        return [
            _without_fraud_account_number(item, inside_fraud_account=inside_fraud_account)
            for item in value
        ]
    return value


def _skill_name(selection: Selection) -> str:
    """화면에 쓸 스킬 이름 — 카드가 광고한 이름을 쓴다 (허브가 별칭을 만들지 않는다)."""
    return next(
        (skill["name"] for skill in selection.agent.skills if skill["id"] == selection.skill_id),
        selection.skill_id,
    )


def _skip(selection: Selection, code: str, reason: str) -> dict:
    return {
        "agent_id": selection.agent_id,
        "skill_id": selection.skill_id,
        "code": code,
        "reason": reason,
    }


def _is_skipped(skipped: list[dict], agent_id: str) -> bool:
    return any(item["agent_id"] == agent_id for item in skipped)
