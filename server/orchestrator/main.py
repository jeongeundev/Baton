"""Baton 사용자 HTTP 인터페이스."""

import asyncio
import json
import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from time import monotonic

import httpx
from fastapi import FastAPI, Header, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from server.orchestrator import (
    audit,
    brain,
    capabilities,
    consent,
    consult,
    diagnosis,
    dispatch,
    mandate,
    profile,
    registry,
    session,
    work,
    workflows,
    discovery,
)
from server.orchestrator.db import init_db

DEMO_NOTICE = "데모 서비스 — 실제 피해 시 112·1332"
WEB_ORIGINS_ENV = "BATON_WEB_ORIGINS"
BASE_URL_ENV = "BATON_BASE_URL"
# SQLite 단일 프로세스에서 250ms 폴링은 활동 패널에 충분히 즉각적이면서 조회 부하를 제한한다.
SSE_POLL_INTERVAL_SECONDS = 0.25
# 일반적인 프록시 유휴 제한보다 짧게 보내 연결을 유지한다.
SSE_HEARTBEAT_INTERVAL_SECONDS = 15.0


class ConsentRequest(BaseModel):
    choice: str | None = None


class ReportNumberRequest(BaseModel):
    work_id: str
    report_number: str


class RegistrationRequest(BaseModel):
    card_url: str


class BrainQuestionRequest(BaseModel):
    question: str


class StartSessionRequest(BaseModel):
    # 상담만 하러 온 사용자의 계좌·거래를 허브가 받아 둘 이유가 없다 (ADR-004)
    with_profile: bool = True


class ConsultMatchRequest(BaseModel):
    goal: str


class ConsultThreadRequest(BaseModel):
    capability_id: str
    agent_ids: list[str]


class ConsultTurnRequest(BaseModel):
    message: str
    agent_ids: list[str] | None = None


class ResumeRequest(BaseModel):
    approve: bool


def _error(status: int, code: str, reason: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"code": code, "reason": reason})


def _work(item: work.Work) -> dict:
    result_type = item.detail.get("result_type")
    result_labels = {"draft_received": "초안 수령", "registration": "등록 완료"}
    status_label = (
        result_labels.get(result_type, work.STATUS_LABELS[item.status])
        if item.status is work.WorkStatus.FILED
        else work.STATUS_LABELS[item.status]
    )
    return {**asdict(item), "result_type": result_type, "status_label": status_label}


def _agent(item: registry.RegisteredAgent) -> dict:
    return {
        **asdict(item),
        "scope": "global" if item.owner_session_id is None else "session",
    }


def _network_agent(item: registry.RegisteredAgent) -> dict:
    """네트워크 화면이 기관을 가리키는 데 필요한 최소값."""
    return {"id": item.id, "name": item.name}


def _network_workflow(
    workflow: workflows.WorkflowDef,
    covering: dict[str, list[registry.RegisteredAgent]],
) -> dict:
    """업무 하나가 지금 네트워크로 성립하는지와, 비어 있다면 어느 능력이 비었는지.

    세션 프로필에 따라 달라지는 bind 는 여기서 풀지 않는다 — 네트워크 개요가 답하는 것은
    "이 능력을 가진 인증 기관이 하나라도 있는가"이지 "누가 맡는가"가 아니다.
    """
    steps = [
        {
            "step_id": step.id,
            "capability": step.capability,
            "capability_name": capabilities.get(step.capability).name,
            "reason": step.reason,
            "bind": step.bind.kind.value,
            "depends_on": step.depends_on,
            "covered": bool(covering.get(step.capability)),
            "agents": [_network_agent(agent) for agent in covering.get(step.capability, [])],
        }
        for step in workflow.steps
    ]
    missing = [
        {"capability": step["capability"], "capability_name": step["capability_name"]}
        for step in steps
        if not step["covered"]
    ]
    return {
        "id": workflow.id,
        "title": workflow.title,
        "steps": steps,
        "missing": missing,
        "executable": not missing,
    }


def _advisor(item: consult.Advisor) -> dict:
    capability = capabilities.get(item.capability_id)
    return {
        "agent_id": item.agent_id,
        "name": item.name,
        "institution": item.institution,
        "capability": {
            "id": capability.id,
            "name": capability.name,
            "can_execute": capability.can_execute,
        },
        # 이 기관이 정책으로 받겠다고 선언한 필드. 그 밖의 것은 최소화가 차단한다.
        "accepts": item.accepts,
    }


def _thread(thread: consult.Thread) -> dict:
    return {
        "id": thread.id,
        "capability_id": thread.capability_id,
        "agent_ids": thread.agent_ids,
        "constraints": thread.constraints,
        "created_at": thread.created_at,
        "updated_at": thread.updated_at,
    }


def _turn(turn: consult.Turn) -> dict:
    return {
        "id": turn.id,
        "seq": turn.seq,
        "message": turn.message,
        "plan": turn.plan,
        "responses": turn.responses,
        "comparison": turn.comparison,
        "created_at": turn.created_at,
    }


def _agent_missing(session_id: str, agent_id: str) -> bool:
    return registry.get_agent(agent_id, session_id=session_id) is None


def _delegation_fields(session_id: str) -> dict[str, list[str]]:
    return {
        event.work_id: event.detail.get("fields", [])
        for event in audit.list_events_of_type(
            session_id=session_id, type=audit.DELEGATION_STARTED
        )
        if event.work_id is not None
    }


def _payload_paths(
    session_id: str, workflow: workflows.WorkflowDef, choice_value: str | None
):
    stored = profile.load_profile(session_id)
    diagnosed = next(
        item
        for item in work.list_works(session_id)
        if item.kind is work.WorkKind.DIAGNOSIS and item.workflow_id == workflow.id
    )
    context = workflows.PayloadContext(
        session_id=session_id, profile=stored, diagnosis=diagnosed.detail,
        choice=_choice_option(workflow, choice_value),
    )
    return workflows.payload_paths(workflow, context)


def _choice_option(workflow: workflows.WorkflowDef, value: str | None) -> dict | None:
    if workflow.choice is None or value is None:
        return None
    return workflow.choice.options[value]


def _require_session(session_id: str) -> session.Session:
    return session.require_session(session_id)


def _active_consent(session_id: str) -> consent.Consent:
    active = consent.get_active_consent(session_id)
    if active is None:
        raise consent.ConsentError("no_consent", "착수 동의가 없다")
    return active


def _ensure_user_tasks(session_id: str, workflow: workflows.WorkflowDef) -> None:
    """workflow 가 선언한 "사용자가 직접 할 일" Work 를 멱등하게 만든다."""
    # 멱등 키가 kind 뿐이면 다른 workflow 가 선언한 같은 종류의 할 일이 조용히 생략된다
    existing = {(item.workflow_id, item.kind) for item in work.list_works(session_id)}
    for task in workflow.user_tasks:
        kind = work.WorkKind(task.kind)
        if (workflow.id, kind) in existing:
            continue
        work.create_work(
            session_id=session_id,
            kind=kind,
            title=task.title,
            status=work.INITIAL_STATUS[kind],
            detail=task.detail,
            workflow_id=workflow.id,
        )
        existing.add((workflow.id, kind))


def create_orchestrator_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db()
        app.state.dispatch_tasks = set()
        async with httpx.AsyncClient(timeout=10) as http_client:
            app.state.http_client = http_client
            yield
            if app.state.dispatch_tasks:
                await asyncio.gather(*app.state.dispatch_tasks, return_exceptions=True)

    app = FastAPI(title="Baton 오케스트레이터", lifespan=lifespan)
    origins = [
        value.strip()
        for value in os.environ.get(WEB_ORIGINS_ENV, "http://localhost:3000").split(",")
        if value.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(session.SessionError)
    async def session_error(_request: Request, error: session.SessionError):
        status = 404 if error.code == "not_found" else 429
        reason = "세션을 찾을 수 없다" if error.code == "not_found" else "LLM 호출 한도를 초과했다"
        return _error(status, error.code, reason)

    @app.exception_handler(consent.ConsentError)
    async def consent_error(_request: Request, error: consent.ConsentError):
        return _error(409, error.code, str(error))

    @app.exception_handler(mandate.MandateError)
    async def mandate_error(_request: Request, error: mandate.MandateError):
        return _error(404 if error.code == "not_found" else 409, error.code, str(error))

    @app.exception_handler(workflows.UnknownWorkflow)
    async def workflow_error(_request: Request, error: workflows.UnknownWorkflow):
        return _error(400, "unknown_workflow", str(error))

    @app.exception_handler(work.InvalidTransition)
    async def transition_error(_request: Request, error: work.InvalidTransition):
        return _error(409, "invalid_transition", str(error))

    @app.exception_handler(profile.MydataError)
    async def mydata_error(_request: Request, error: profile.MydataError):
        return _error(400, "mydata_error", str(error))

    @app.exception_handler(consult.ConsultError)
    async def consult_error(request: Request, error: consult.ConsultError):
        status = 404 if error.code == "thread_not_found" else 422
        return _error(status, error.code, str(error))

    @app.exception_handler(brain.BrainUnavailable)
    async def brain_unavailable(_request: Request, error: brain.BrainUnavailable):
        return _error(503, "brain_unavailable", str(error))

    @app.post("/sessions", status_code=201)
    async def start_user_session(request: Request, body: StartSessionRequest | None = None):
        # 데모 세션은 늘 같은 시작점에서 출발해야 한다 — 앞 심사자가 옮겨 놓은 자동이체가
        # 남아 있으면 다음 심사자는 할 일이 없는 화면을 본다. 훅은 run.py 가 주입한다.
        reset_agents = getattr(request.app.state, "reset_agent_demo_state", None)
        if reset_agents is not None:
            reset_agents()

        started = await session.start_session(
            base_url=os.environ.get(BASE_URL_ENV, "http://localhost:8000"),
            http_client=request.app.state.http_client,
            with_profile=body.with_profile if body is not None else True,
        )
        return {
            "session_id": started.id,
            "profile": profile.masked_profile(started.id),
            "demo_notice": DEMO_NOTICE,
        }

    @app.get("/sessions/{session_id}")
    async def get_user_session(session_id: str):
        found = _require_session(session_id)
        return {
            "session_id": found.id,
            "created_at": found.created_at,
            "profile": profile.masked_profile(found.id),
            "llm_calls_remaining": session.LLM_CALL_LIMIT - found.llm_calls,
        }

    @app.post("/sessions/{session_id}/diagnosis")
    async def run_diagnosis(session_id: str):
        _require_session(session_id)
        return {
            "cards": [
                {"card": item.card, "work": _work(item.work) if item.work else None}
                for item in diagnosis.diagnose(session_id)
            ]
        }

    @app.get("/sessions/{session_id}/diagnosis")
    async def get_diagnosis(session_id: str):
        _require_session(session_id)
        diagnosed = [
            item
            for item in work.list_works(session_id)
            if item.kind is work.WorkKind.DIAGNOSIS
        ]
        if not diagnosed:
            # web 은 이 코드를 보고 POST 로 진단을 실행한다 (SessionWorkspace.tsx)
            return _error(404, "diagnosis_not_found", "진단 결과가 없다")
        return {
            "cards": [{"card": item.detail, "work": _work(item)} for item in diagnosed]
        }

    @app.get("/sessions/{session_id}/consent-card")
    async def get_consent_card(session_id: str, workflow_id: str):
        _require_session(session_id)
        workflow = workflows.get(workflow_id)
        result = discovery.resolve(workflow, session_id=session_id)
        # 동의 카드는 사용자가 고르기 전에 필드 목록을 보여준다 — payload_paths 는 필드 경로라
        # 선택값에 무관하므로 어떤 옵션으로 계산해도 같다
        sample = next(iter(workflow.choice.options)) if workflow.choice else None
        scope = consent.build_consent_scope(result, payload_paths=_payload_paths(session_id, workflow, sample))
        return {
            "workflow_id": workflow.id, "title": workflow.title,
            "steps": scope["steps"],
            "skipped": [asdict(item) for item in result.skipped],
            "scope": scope, "choice": asdict(workflow.choice) if workflow.choice else None,
        }

    @app.post("/sessions/{session_id}/consent", status_code=201)
    async def grant_user_consent(
        session_id: str,
        body: ConsentRequest,
        workflow_id: str,
    ):
        _require_session(session_id)
        workflow = workflows.get(workflow_id)
        if workflow.choice is not None and body.choice not in workflow.choice.options:
            return _error(400, "unknown_choice", "알 수 없는 선택값이다")
        # 선언이 없는 workflow 는 사용자가 무엇을 보내든 고를 것이 없다
        chosen = body.choice if workflow.choice is not None else None
        # 동의 카드와 같은 workflow 로 다시 선별한다 — 화면에 보인 것과 나갈 것이 같아야 한다
        resolution = discovery.resolve(workflow, session_id=session_id)
        scope = {
            **consent.build_consent_scope(resolution, payload_paths=_payload_paths(session_id, workflow, chosen)),
            # 허브는 Choice.key 가 무엇인지 모른다 — 저장은 늘 "choice" 다
            "choice": chosen,
        }
        granted = consent.grant_consent(
            session_id=session_id, scope=scope
        )
        _ensure_user_tasks(session_id, workflow)
        return {**asdict(granted), "choice": chosen}

    @app.delete("/sessions/{session_id}/consent")
    async def revoke_user_consent(session_id: str):
        _require_session(session_id)
        return asdict(consent.revoke_consent(_active_consent(session_id).id))

    @app.post("/sessions/{session_id}/mandate", status_code=201)
    async def issue_user_mandate(session_id: str):
        _require_session(session_id)
        active = _active_consent(session_id)
        grants = {step["step_id"]: step["capability"] for step in active.scope["steps"]}
        issued = mandate.issue_mandate(session_id=session_id, grants=grants)
        return {
            "mandate_id": issued.id,
            "issued_at": issued.issued_at,
            "expires_at": issued.expires_at,
            "grants": issued.scope["grants"],
            "revoked_at": issued.revoked_at,
        }

    @app.delete("/sessions/{session_id}/mandate")
    async def revoke_user_mandate(session_id: str):
        _require_session(session_id)
        active = mandate.get_active_mandate(session_id)
        if active is None:
            raise mandate.MandateError("not_found", "활성 위임장이 없다")
        return asdict(mandate.revoke_mandate(active.id))

    async def run_dispatch(*, session_id: str, workflow, mandate_id: str):
        try:
            outcome = await dispatch.advance(session_id=session_id, workflow=workflow, mandate_id=mandate_id, http_client=app.state.http_client)
        except Exception as error:
            audit.record(
                session_id=session_id,
                actor="hub",
                type=audit.FLOW_FAILED,
                detail={"reason": str(error), "error_type": type(error).__name__},
            )
            session.finish_execution(session_id, "failed")
        else:
            if outcome.finished:
                session.finish_execution(session_id, "completed")
            else:
                session.pause_execution(session_id)

    async def run_resume(*, session_id: str, work_id: str, workflow, mandate_id: str):
        try:
            outcome = await dispatch.resume(session_id=session_id, work_id=work_id, workflow=workflow, mandate_id=mandate_id, http_client=app.state.http_client)
        except Exception as error:
            audit.record(session_id=session_id, actor="hub", type=audit.FLOW_FAILED, detail={"reason": str(error), "error_type": type(error).__name__}, work_id=work_id)
            session.finish_execution(session_id, "failed")
        else:
            session.finish_execution(session_id, "completed") if outcome.finished else session.pause_execution(session_id)

    @app.post("/sessions/{session_id}/dispatch", status_code=202)
    async def start_dispatch(session_id: str):
        _require_session(session_id)
        active_consent = _active_consent(session_id)
        active_mandate = mandate.get_active_mandate(session_id)
        if active_mandate is None:
            raise mandate.MandateError("not_found", "활성 위임장이 없다")
        workflow = workflows.get(active_consent.scope["workflow_id"])
        for step in active_consent.scope["steps"]:
            mandate.verify_mandate(
                active_mandate.id,
                session_id=session_id,
                step_id=step["step_id"],
                capability=step["capability"],
            )
        if not session.acquire_execution(session_id):
            return _error(409, "execution_already_started", "이미 실행 중이거나 끝난 세션이다")

        task = asyncio.create_task(
            run_dispatch(
                session_id=session_id,
                workflow=workflow,
                mandate_id=active_mandate.id,
            )
        )
        tasks = getattr(app.state, "dispatch_tasks", None)
        if tasks is None:
            tasks = app.state.dispatch_tasks = set()
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        return {"started": True, "steps": [item["step_id"] for item in active_consent.scope["steps"]]}

    @app.get("/sessions/{session_id}/works")
    async def list_user_works(session_id: str):
        _require_session(session_id)
        return {"items": [_work(item) for item in work.list_works(session_id)]}

    @app.post("/sessions/{session_id}/works/{work_id}/resume")
    async def resume_work(session_id: str, work_id: str, body: ResumeRequest):
        _require_session(session_id)
        target = work.get_work(work_id)
        if target is None or target.session_id != session_id or target.status is not work.WorkStatus.AWAITING_INPUT:
            return _error(409, "invalid_work_state", "추가 확인 대기 중인 Work가 아니다")
        active = mandate.get_active_mandate(session_id)
        if active is None:
            raise mandate.MandateError("not_found", "활성 위임장이 없다")
        workflow = workflows.get(target.workflow_id)
        if not body.approve:
            return _work(dispatch.decline_input(session_id=session_id, work_id=work_id))
        if not session.acquire_execution(session_id):
            return _error(409, "execution_already_started", "이미 실행 중이거나 끝난 세션이다")
        task = asyncio.create_task(run_resume(session_id=session_id, work_id=work_id, workflow=workflow, mandate_id=active.id))
        app.state.dispatch_tasks.add(task)
        task.add_done_callback(app.state.dispatch_tasks.discard)
        return JSONResponse(status_code=202, content={"started": True, "work_id": work_id})

    @app.get("/sessions/{session_id}/inbox")
    async def get_inbox(session_id: str):
        _require_session(session_id)
        works = work.list_works(session_id)
        active_consent = consent.get_active_consent(session_id)
        items = []
        if any(item.kind is work.WorkKind.DIAGNOSIS for item in works) and active_consent is None:
            items.append({"type": "consent", "title": "긴급 대응 착수 동의"})
        if active_consent is not None and mandate.get_active_mandate(session_id) is None:
            items.append({"type": "mandate", "title": "기관 신청 제출 위임장 승인"})
        for item in works:
            if item.kind is work.WorkKind.DELEGATION and item.status is work.WorkStatus.AWAITING_INPUT:
                needs = item.detail.get("needs", {})
                agent = registry.get_agent(item.agent_id, session_id=session_id) if item.agent_id else None
                items.append({"type": "input_required", "work_id": item.id, "title": item.title, "agent_id": item.agent_id, "agent_name": agent.name if agent else item.agent_id, "step_id": item.detail.get("step_id"), "needs": needs})
            elif item.kind is work.WorkKind.POLICE_REPORT and item.status is work.WorkStatus.IN_PROGRESS:
                items.append({"type": "police_report", "work_id": item.id, "title": item.title})
            elif item.kind is work.WorkKind.DEADLINE and item.status in {
                work.WorkStatus.IN_PROGRESS,
                work.WorkStatus.AWAITING_APPROVAL,
            }:
                items.append(
                    {"type": "deadline", "work_id": item.id, "title": item.title, "due_at": item.due_at}
                )
        return {"items": items}

    @app.post("/sessions/{session_id}/brain/question")
    async def answer_brain_question(session_id: str, body: BrainQuestionRequest):
        _require_session(session_id)
        if not body.question.strip():
            return _error(400, "empty_question", "질문을 입력해야 한다")
        result = await brain.answer_question(
            session_id=session_id, question=body.question.strip()
        )
        return {"answer": result.text, "llm_calls_remaining": result.llm_calls_remaining}

    @app.get("/sessions/{session_id}/brain/response-plan")
    async def get_brain_response_plan(session_id: str):
        _require_session(session_id)
        result = await brain.summarize_response_plan(session_id=session_id)
        return {"plan": result.text, "llm_calls_remaining": result.llm_calls_remaining}

    @app.post("/sessions/{session_id}/registry")
    async def register_company_agent(
        request: Request, session_id: str, body: RegistrationRequest
    ):
        _require_session(session_id)
        result = await registry.register_agent(
            card_url=body.card_url,
            registered_by="corp",
            session_id=session_id,
            http_client=request.app.state.http_client,
        )
        if not result.accepted:
            return JSONResponse(
                status_code=422,
                content={
                    "accepted": False,
                    "reason_code": result.reason_code,
                    "reason": result.reason,
                },
            )
        return JSONResponse(
            status_code=201,
            content={"accepted": True, "agent": _agent(result.agent)},
        )

    @app.get("/sessions/{session_id}/registry")
    async def list_company_agents(session_id: str):
        _require_session(session_id)
        return {"items": [_agent(item) for item in registry.list_agents(session_id=session_id)]}

    @app.get("/sessions/{session_id}/requests/{agent_id}")
    async def list_company_requests(session_id: str, agent_id: str):
        _require_session(session_id)
        if _agent_missing(session_id, agent_id):
            return _error(404, "agent_not_found", "이 세션에서 볼 수 없는 에이전트다")
        fields = _delegation_fields(session_id)
        items = [
            {
                "work_id": item.id,
                "title": item.title,
                "status": item.status,
                "status_label": _work(item)["status_label"],
                "result_type": item.detail.get("result_type"),
                "created_at": item.created_at,
                "updated_at": item.updated_at,
                "elapsed_ms": item.detail.get("elapsed_ms"),
                "receipt_number": item.detail.get("receipt_number"),
                # 상담 요청은 접수번호 대신 몇 건을 답했는지가 반환 결과다
                "recommended_count": item.detail.get("recommended_count"),
                "fields": fields.get(item.id, []),
            }
            for item in work.list_works(session_id)
            if item.kind is work.WorkKind.DELEGATION
            and item.agent_id == agent_id
            and item.id in fields
        ]
        return {"items": items}

    @app.post("/sessions/{session_id}/requests/{agent_id}/{work_id}/ack")
    async def acknowledge_company_request(session_id: str, agent_id: str, work_id: str):
        _require_session(session_id)
        if _agent_missing(session_id, agent_id):
            return _error(404, "agent_not_found", "이 세션에서 볼 수 없는 에이전트다")
        item = work.get_work(work_id)
        if (
            item is None
            or item.session_id != session_id
            or item.kind is not work.WorkKind.DELEGATION
            or item.agent_id != agent_id
            or item.id not in _delegation_fields(session_id)
        ):
            return _error(404, "request_not_found", "이 기관에 도착한 요청이 아니다")
        return _work(work.transition(item.id, work.WorkStatus.CONFIRMED))

    @app.get("/sessions/{session_id}/stats/{agent_id}")
    async def get_company_stats(session_id: str, agent_id: str):
        _require_session(session_id)
        if _agent_missing(session_id, agent_id):
            return _error(404, "agent_not_found", "이 세션에서 볼 수 없는 에이전트다")
        arrived_work_ids = _delegation_fields(session_id)
        relevant = [
            item
            for item in work.list_works(session_id)
            if item.kind is work.WorkKind.DELEGATION
            and item.agent_id == agent_id
            and item.id in arrived_work_ids
        ]
        by_status: dict[str, int] = {}
        for item in relevant:
            by_status[item.status] = by_status.get(item.status, 0) + 1
        return {"agent_id": agent_id, "total": len(relevant), "by_status": by_status}

    @app.get("/sessions/{session_id}/events")
    async def stream_user_events(
        request: Request,
        session_id: str,
        since_id: int | None = Query(None, ge=0),
        last_event_id: int | None = Header(None, alias="Last-Event-ID", ge=0),
    ):
        _require_session(session_id)
        cursor = since_id if since_id is not None else (last_event_id or 0)

        async def event_stream():
            nonlocal cursor
            last_sent_at = monotonic()
            while not await request.is_disconnected():
                events = audit.list_events(session_id=session_id, since_id=cursor)
                if events:
                    for item in events:
                        payload = json.dumps(
                            asdict(item), ensure_ascii=False, separators=(",", ":")
                        )
                        yield f"id: {item.id}\nevent: {item.type}\ndata: {payload}\n\n"
                        cursor = item.id
                        last_sent_at = monotonic()
                    continue
                if monotonic() - last_sent_at >= SSE_HEARTBEAT_INTERVAL_SECONDS:
                    yield ": heartbeat\n\n"
                    last_sent_at = monotonic()
                await asyncio.sleep(SSE_POLL_INTERVAL_SECONDS)

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/sessions/{session_id}/report-number")
    async def submit_report_number(session_id: str, body: ReportNumberRequest):
        _require_session(session_id)
        item = work.get_work(body.work_id)
        if item is None or item.session_id != session_id or item.kind is not work.WorkKind.POLICE_REPORT:
            return _error(404, "police_work_not_found", "이 세션의 경찰 신고 Work가 아니다")
        if not body.report_number.strip():
            return _error(400, "invalid_report_number", "사건접수번호를 입력해야 한다")
        return _work(
            work.transition(
                item.id,
                work.WorkStatus.FILED,
                detail_patch={"report_number": body.report_number.strip()},
            )
        )

    @app.get("/sessions/{session_id}/consult/advisors")
    async def list_consult_advisors(session_id: str, capability_id: str | None = Query(default=None)):
        """등록된 상담 AI — 어느 영역을 담당하고 무엇을 받는지까지 밝힌다."""
        _require_session(session_id)
        return {
            "items": [
                _advisor(item)
                for item in consult.available_advisors(
                    session_id=session_id, capability_id=capability_id
                )
            ]
        }

    @app.post("/sessions/{session_id}/consult/match", status_code=200)
    async def match_consult(session_id: str, request: ConsultMatchRequest):
        """목적을 수행할 능력을 고르고 그 능력을 가진 등록 기관을 추천한다.

        고르는 일을 사용자에게 미루면 허브는 AI 목록에 지나지 않는다. 등록이 늘어날수록
        목록에서 고르는 것은 불가능해지므로, 진입은 목록이 아니라 목적이어야 한다.
        """
        _require_session(session_id)
        found = await consult.match(session_id=session_id, goal=request.goal)
        return {
            "goal": found.goal,
            "matched": found.matched,
            "capability": (
                None
                if found.capability_id is None
                else {"id": found.capability_id, "name": found.capability_name}
            ),
            "reason": found.reason,
            "recommended": [_advisor(item) for item in found.recommended],
            # 왜 빠졌는지까지 보여야 선별이 실제로 일어났음이 확인된다
            "not_recommended": [
                {**_advisor(item), "excluded_reason": reason}
                for item, reason in found.not_recommended
            ],
        }

    @app.post("/sessions/{session_id}/consult", status_code=201)
    async def open_consult_thread(session_id: str, request: ConsultThreadRequest):
        _require_session(session_id)
        thread = consult.open_thread(
            session_id=session_id,
            capability_id=request.capability_id,
            agent_ids=request.agent_ids,
        )
        return {"thread": _thread(thread), "turns": []}

    @app.get("/sessions/{session_id}/consult")
    async def get_consult_thread(session_id: str):
        """새로고침 뒤 이어 열 스레드. 없으면 화면이 새로 만든다."""
        _require_session(session_id)
        thread = consult.latest_thread(session_id=session_id)
        if thread is None:
            return _error(404, "thread_not_found", "상담 스레드가 없다")
        return {
            "thread": _thread(thread),
            "turns": [_turn(item) for item in consult.list_turns(thread.id)],
        }

    @app.post("/sessions/{session_id}/consult/{thread_id}/turn", status_code=201)
    async def ask_consult(session_id: str, thread_id: str, request: Request, body: ConsultTurnRequest):
        _require_session(session_id)
        turn = await consult.ask(
            session_id=session_id,
            thread_id=thread_id,
            message=body.message,
            agent_ids=body.agent_ids,
            http_client=request.app.state.http_client,
        )
        thread = consult.get_thread(thread_id, session_id=session_id)
        return {"thread": _thread(thread), "turn": _turn(turn)}

    @app.get("/network")
    async def network(session_id: str | None = Query(default=None)):
        """세션 없이 보는 네트워크 개요 — 등록 기관·능력과, 업무마다 비어 있는 자리.

        판정은 discovery 와 같은 기준(registry.find_by_capability)을 쓴다. 화면이 자기
        기준으로 다시 세면 "능력이 없어 실행할 수 없다"는 서버의 말과 어긋날 수 있다.
        """
        covering = {
            capability_id: registry.find_by_capability(capability_id, session_id=session_id)
            for capability_id in capabilities.CAPABILITIES
        }
        by_agent: dict[str, list[dict]] = {}
        for capability_id, agents in covering.items():
            for agent in agents:
                by_agent.setdefault(agent.id, []).append(
                    {"id": capability_id, "name": capabilities.get(capability_id).name}
                )

        return {
            "agents": [
                {
                    "id": item.id,
                    "name": item.name,
                    "institution": item.institution,
                    "registered_by": item.registered_by,
                    "capabilities": by_agent.get(item.id, []),
                }
                for item in registry.list_agents(session_id=session_id)
            ],
            "capabilities": [
                {
                    "id": capability_id,
                    "name": capabilities.get(capability_id).name,
                    "agents": [_network_agent(agent) for agent in agents],
                }
                for capability_id, agents in covering.items()
            ],
            "workflows": [
                _network_workflow(item, covering) for item in workflows.all_workflows()
            ],
        }

    @app.get("/meta")
    async def meta():
        return {"demo_notice": DEMO_NOTICE}

    return app
