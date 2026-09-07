import type {
  CompanyRequest,
  ConsultAdvisor,
  ConsultMatch,
  ConsultState,
  ConsultTurnResult,
  CompanyStats,
  Consent,
  ConsentCard,
  DiagnosisResponse,
  DispatchStarted,
  GrantedConsent,
  InboxItem,
  IssuedMandate,
  Mandate,
  Meta,
  Network,
  RegisteredAgent,
  RegistrationResult,
  ResumeResult,
  SessionInfo,
  StartedSession,
  Work,
} from "@/types/api";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly reason: string;

  constructor(status: number, code: string, reason: string) {
    super(reason);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.reason = reason;
  }
}

export function apiBase(): string {
  return (process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000").replace(/\/$/, "");
}

export function getNetwork(sessionId?: string | null): Promise<Network> {
  const query = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return request<Network>(`/network${query}`);
}

export function eventsUrl(sessionId: string): string {
  return `${apiBase()}/sessions/${encodeURIComponent(sessionId)}/events`;
}

async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  const error = body && typeof body === "object" ? body as Record<string, unknown> : {};
  const code = typeof error.code === "string" ? error.code : "unknown";
  const reason = typeof error.reason === "string" ? error.reason : response.statusText;
  return new ApiError(response.status, code, reason);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase()}${path}`, init);
  if (!response.ok) throw await toApiError(response);
  return response.json() as Promise<T>;
}

function sessionPath(sessionId: string, suffix = ""): string {
  return `/sessions/${encodeURIComponent(sessionId)}${suffix}`;
}

// 어떤 업무에 대한 동의인지는 이제 호출자가 말한다 — 서버에 기본 workflow 는 없다
function workflowQuery(workflowId: string): string {
  return `workflow_id=${encodeURIComponent(workflowId)}`;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
}

// 상담만 하러 온 사용자의 계좌·거래는 받지 않는다 — 실행 흐름 진입만 프로필을 받는다
export function startSession(withProfile = true): Promise<StartedSession> {
  return post("/sessions", { with_profile: withProfile });
}

export function getSession(sessionId: string): Promise<SessionInfo> {
  return request(sessionPath(sessionId));
}

export function runDiagnosis(sessionId: string): Promise<DiagnosisResponse> {
  return post(sessionPath(sessionId, "/diagnosis"));
}

export function getDiagnosis(sessionId: string): Promise<DiagnosisResponse> {
  return request(sessionPath(sessionId, "/diagnosis"));
}

export function getConsentCard(sessionId: string, workflowId: string): Promise<ConsentCard> {
  return request(sessionPath(sessionId, `/consent-card?${workflowQuery(workflowId)}`));
}

export function grantConsent(
  sessionId: string,
  workflowId: string,
  choice: string | null,
): Promise<GrantedConsent> {
  return post(sessionPath(sessionId, `/consent?${workflowQuery(workflowId)}`), { choice });
}

export function revokeConsent(sessionId: string): Promise<Consent> {
  return request(sessionPath(sessionId, "/consent"), { method: "DELETE" });
}

export function issueMandate(sessionId: string): Promise<IssuedMandate> {
  return post(sessionPath(sessionId, "/mandate"));
}

export function revokeMandate(sessionId: string): Promise<Mandate> {
  return request(sessionPath(sessionId, "/mandate"), { method: "DELETE" });
}

export function startDispatch(sessionId: string): Promise<DispatchStarted> {
  return post(sessionPath(sessionId, "/dispatch"));
}

export async function listWorks(sessionId: string): Promise<Work[]> {
  const response = await request<{ items: Work[] }>(sessionPath(sessionId, "/works"));
  return response.items;
}

export async function getInbox(sessionId: string): Promise<InboxItem[]> {
  const response = await request<{ items: InboxItem[] }>(sessionPath(sessionId, "/inbox"));
  return response.items;
}

// 승인은 202 {started, work_id}, 거부는 200 Work 로 응답이 갈린다 — 보낸 쪽이 아는 사실이므로 여기서 판별한다
export async function resumeWork(
  sessionId: string,
  workId: string,
  approve: boolean,
): Promise<ResumeResult> {
  const path = sessionPath(sessionId, `/works/${encodeURIComponent(workId)}/resume`);
  if (approve) {
    const started = await post<{ started: boolean; work_id: string }>(path, { approve: true });
    return { started: true, work_id: started.work_id };
  }
  return { started: false, work: await post<Work>(path, { approve: false }) };
}

export function submitReportNumber(
  sessionId: string,
  workId: string,
  reportNumber: string,
): Promise<Work> {
  return post(sessionPath(sessionId, "/report-number"), {
    work_id: workId,
    report_number: reportNumber,
  });
}

export function getResponsePlan(
  sessionId: string,
): Promise<{ plan: string; llm_calls_remaining: number }> {
  return request(sessionPath(sessionId, "/brain/response-plan"));
}

export function askBrain(
  sessionId: string,
  question: string,
): Promise<{ answer: string; llm_calls_remaining: number }> {
  return post(sessionPath(sessionId, "/brain/question"), { question });
}

export function getMeta(): Promise<Meta> {
  return request("/meta");
}

export async function listAgents(sessionId: string): Promise<RegisteredAgent[]> {
  const response = await request<{ items: RegisteredAgent[] }>(
    sessionPath(sessionId, "/registry"),
  );
  return response.items;
}

export async function registerAgent(
  sessionId: string,
  cardUrl: string,
): Promise<RegistrationResult> {
  const response = await fetch(`${apiBase()}${sessionPath(sessionId, "/registry")}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ card_url: cardUrl }),
  });
  if (response.status === 201 || response.status === 422) {
    return response.json() as Promise<RegistrationResult>;
  }
  throw await toApiError(response);
}

export async function listRequests(
  sessionId: string,
  agentId: string,
): Promise<CompanyRequest[]> {
  const response = await request<{ items: CompanyRequest[] }>(
    sessionPath(sessionId, `/requests/${encodeURIComponent(agentId)}`),
  );
  return response.items;
}

export function ackRequest(
  sessionId: string,
  agentId: string,
  workId: string,
): Promise<Work> {
  return post(
    sessionPath(
      sessionId,
      `/requests/${encodeURIComponent(agentId)}/${encodeURIComponent(workId)}/ack`,
    ),
  );
}

export function getStats(sessionId: string, agentId: string): Promise<CompanyStats> {
  return request(sessionPath(sessionId, `/stats/${encodeURIComponent(agentId)}`));
}

// ── 상담 협업 ─────────────────────────────────────────────────────────────

export function listAdvisors(
  sessionId: string,
  capabilityId?: string,
): Promise<{ items: ConsultAdvisor[] }> {
  const query = capabilityId ? `?capability_id=${encodeURIComponent(capabilityId)}` : "";
  return request(sessionPath(sessionId, `/consult/advisors${query}`));
}

// 진입은 목록이 아니라 목적이다 — 어느 AI 에 물을지는 허브가 능력으로 좁혀 준다
export function matchConsult(sessionId: string, goal: string): Promise<ConsultMatch> {
  return post(sessionPath(sessionId, "/consult/match"), { goal });
}

export function openConsultThread(
  sessionId: string,
  capabilityId: string,
  agentIds: string[],
): Promise<ConsultState> {
  return post(sessionPath(sessionId, "/consult"), {
    capability_id: capabilityId,
    agent_ids: agentIds,
  });
}

export function getConsultThread(sessionId: string): Promise<ConsultState> {
  return request(sessionPath(sessionId, "/consult"));
}

// agentIds 를 주면 Workspace 구성을 먼저 갱신하고 그 안에서 라우팅한다
export function askConsult(
  sessionId: string,
  threadId: string,
  message: string,
  agentIds?: string[],
): Promise<ConsultTurnResult> {
  return post(sessionPath(sessionId, `/consult/${encodeURIComponent(threadId)}/turn`), {
    message,
    ...(agentIds === undefined ? {} : { agent_ids: agentIds }),
  });
}
