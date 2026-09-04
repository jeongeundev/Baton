// server/orchestrator/profile.py masked_profile
export interface MaskedProfile {
  institution_name: string;
  holder: {
    name: string;
    birth_date: string;
    address: string;
    phone: string;
    mobile: string;
    email: string;
  };
  accounts: Array<{ account_num: string; prod_name: string }>;
  transaction_count: number;
  period: { from_date: string; to_date: string };
  fetched_at: string;
}

// server/orchestrator/main.py start_user_session
export interface StartedSession {
  session_id: string;
  profile: MaskedProfile;
  demo_notice: string;
}

// server/orchestrator/main.py get_user_session
export interface SessionInfo {
  session_id: string;
  created_at: string;
  profile: MaskedProfile;
  llm_calls_remaining: number;
}

// server/orchestrator/diagnosis.py — 모든 workflow 의 진단 카드가 지키는 공통 계약.
// 허브가 읽는 것도 이 넷뿐이라, 화면도 workflow 를 모른 채 여기까지는 그릴 수 있다.
export interface DiagnosisCard {
  workflow_id: string;
  title: string;
  summary: string;
  actionable: boolean;
}

// server/orchestrator/workflows/fraud_emergency.py _card — 사기 진단만 갖는 근거
export interface FraudDiagnosisCard extends DiagnosisCard {
  suspicious: boolean;
  transaction: {
    occurred_at: string;
    amount_krw: number;
    channel: string;
    counterparty_masked: string;
  } | null;
  signals: Array<{ id: string; label: string; evidence: Record<string, unknown> }>;
  baseline: {
    withdrawal_max_krw: number;
    withdrawal_median_krw: number;
    reviewed_count: number;
    period: { from_date: string; to_date: string };
  };
  confidence: string;
}

export interface DiagnosedCard {
  card: DiagnosisCard;
  work: Work | null;
}

// server/orchestrator/main.py run_diagnosis and get_diagnosis — 성립한 workflow 마다 한 장
export interface DiagnosisResponse {
  cards: DiagnosedCard[];
}

// server/orchestrator/work.py WorkStatus
export type WorkStatus =
  | "diagnosed"
  | "in_progress"
  | "awaiting_approval"
  | "awaiting_input"
  | "filed"
  | "confirmed"
  | "failed";

// server/orchestrator/work.py WorkKind
export type WorkKind = "diagnosis" | "delegation" | "deadline" | "police_report";

// server/orchestrator/work.py Work and server/orchestrator/main.py _work
export interface Work {
  id: string;
  session_id: string;
  kind: WorkKind;
  title: string;
  status: WorkStatus;
  agent_id: string | null;
  due_at: string | null;
  detail: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  workflow_id: string | null;
  result_type: string | null;
  status_label: string;
}

// server/orchestrator/consent.py build_consent_scope
// 동의 범위의 단위는 기관이 아니라 workflow step 이다 (ADR-015)
export interface ConsentStep {
  step_id: string;
  capability: string;
  capability_name: string;
  // pending = 실행 중 앞 step 응답으로 기관이 확정된다
  binding: "resolved" | "pending";
  agent_id: string | null;
  agent_name: string | null;
  role: string | null;
  reason: string;
  fields: string[];
}

export interface ConsentScope {
  workflow_id: string;
  steps: ConsentStep[];
}

// server/orchestrator/discovery.py Skipped
export interface SkippedStep {
  step_id: string;
  capability: string;
  code: string;
  reason: string;
}

// server/orchestrator/workflows/__init__.py Choice
// 무엇을 묻는지는 허브가 아니라 workflow 가 선언한다 — label 외의 키는 workflow 마다 다르다
export interface WorkflowChoice {
  key: string;
  question: string;
  options: Record<string, { label: string; statement?: string }>;
}

// server/orchestrator/main.py get_consent_card
export interface ConsentCard {
  workflow_id: string;
  title: string;
  steps: ConsentStep[];
  skipped: SkippedStep[];
  scope: ConsentScope;
  // 선택지를 선언하지 않은 workflow 는 null 이다
  choice: WorkflowChoice | null;
}

// server/orchestrator/consent.py Consent
export interface Consent {
  id: string;
  session_id: string;
  scope: ConsentScope & { choice?: string | null };
  granted_at: string;
  revoked_at: string | null;
}

// server/orchestrator/main.py grant_user_consent
export type GrantedConsent = Consent & { choice: string | null };

// server/orchestrator/main.py issue_user_mandate
export interface IssuedMandate {
  mandate_id: string;
  issued_at: string;
  expires_at: string;
  grants: Record<string, string>;
  revoked_at: string | null;
}

// server/orchestrator/mandate.py Mandate
export interface Mandate {
  id: string;
  session_id: string;
  scope: { grants: Record<string, string> };
  issued_at: string;
  expires_at: string;
  signature: string;
  revoked_at: string | null;
}

// server/orchestrator/main.py start_dispatch
export interface DispatchStarted {
  started: boolean;
  steps: string[];
}

// server/orchestrator/main.py get_inbox
// 항목마다 키가 다르다 — 판별 union 으로 두어야 어떤 항목에 무엇이 있는지 타입이 말해준다
export interface ConsentInboxItem {
  type: "consent";
  title: string;
}

export interface MandateInboxItem {
  type: "mandate";
  title: string;
}

// A2A Task 가 INPUT_REQUIRED 로 멈춘 위임 — needs 는 기관이 선언한 정책의 optional 안에서만 온다
export interface InputRequiredInboxItem {
  type: "input_required";
  work_id: string;
  title: string;
  agent_id: string;
  agent_name: string;
  step_id: string;
  needs: { fields: string[]; purpose: string };
}

export interface PoliceReportInboxItem {
  type: "police_report";
  work_id: string;
  title: string;
}

export interface DeadlineInboxItem {
  type: "deadline";
  work_id: string;
  title: string;
  due_at: string | null;
}

export type InboxItem =
  | ConsentInboxItem
  | MandateInboxItem
  | InputRequiredInboxItem
  | PoliceReportInboxItem
  | DeadlineInboxItem;

// server/orchestrator/main.py resume_work
// 승인은 202 로 재개만 시작하고 결과는 SSE 가 알린다, 거부는 200 으로 닫힌 Work 를 돌려준다
export type ResumeResult =
  | { started: true; work_id: string }
  | { started: false; work: Work };

// server/orchestrator/audit.py AuditEvent
export interface AuditEvent {
  id: number;
  session_id: string;
  occurred_at: string;
  actor: string;
  type: string;
  work_id: string | null;
  detail: Record<string, unknown>;
}

// server/orchestrator/main.py answer_brain_question and get_brain_response_plan
export type BrainResult =
  | { answer: string; llm_calls_remaining: number }
  | { plan: string; llm_calls_remaining: number };

// server/orchestrator/main.py meta
export interface Meta {
  demo_notice: string;
}

// server/orchestrator/main.py _agent
// server/orchestrator/main.py network — 세션 없이 보는 네트워크 개요
export interface NetworkCapabilityRef {
  id: string;
  name: string;
}

export interface NetworkAgentRef {
  id: string;
  name: string;
}

export interface NetworkAgent {
  id: string;
  name: string;
  institution: string | null;
  registered_by: string;
  capabilities: NetworkCapabilityRef[];
}

export interface NetworkCapability {
  id: string;
  name: string;
  agents: NetworkAgentRef[];
}

export interface NetworkStep {
  step_id: string;
  capability: string;
  capability_name: string;
  reason: string;
  bind: "profile_institution" | "from_reply" | "any";
  depends_on: string | null;
  covered: boolean;
  agents: NetworkAgentRef[];
}

export interface NetworkWorkflow {
  id: string;
  title: string;
  steps: NetworkStep[];
  missing: Array<{ capability: string; capability_name: string }>;
  executable: boolean;
}

export interface Network {
  agents: NetworkAgent[];
  capabilities: NetworkCapability[];
  workflows: NetworkWorkflow[];
}

export interface RegisteredAgent {
  id: string;
  name: string;
  card_url: string;
  rpc_url: string;
  skills: Array<{ id: string; name: string; description: string; tags: string[] }>;
  institution: string | null;
  registered_at: string;
  registered_by: string;
  owner_session_id: string | null;
  scope: "global" | "session";
}

// server/orchestrator/main.py register_company_agent
export type RegistrationResult =
  | { accepted: true; agent: RegisteredAgent }
  | { accepted: false; reason_code: string; reason: string };

// server/orchestrator/main.py list_company_requests
export interface CompanyRequest {
  work_id: string;
  title: string;
  status: WorkStatus;
  status_label: string;
  result_type: string | null;
  created_at: string;
  updated_at: string;
  elapsed_ms: number | null;
  receipt_number: string | null;
  fields: string[];
}

// server/orchestrator/main.py get_company_stats
export interface CompanyStats {
  agent_id: string;
  total: number;
  by_status: Record<string, number>;
}
