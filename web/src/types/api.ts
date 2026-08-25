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

// server/orchestrator/diagnosis.py _card
export interface DiagnosisCard {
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
  summary: string;
}

// server/orchestrator/main.py run_diagnosis and get_diagnosis
export interface DiagnosisResponse {
  card: DiagnosisCard;
  work: Work | null;
}

// server/orchestrator/work.py WorkStatus
export type WorkStatus =
  | "diagnosed"
  | "in_progress"
  | "awaiting_approval"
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
  result_type: string | null;
  status_label: string;
}

// server/orchestrator/consent.py build_consent_scope
export interface ConsentScope {
  agents: string[];
  grants: Record<string, string[]>;
  fields: Record<string, string[]>;
}

// server/orchestrator/main.py get_consent_card
export interface ConsentCard {
  situation: string;
  selected: Array<{
    agent_id: string;
    name: string;
    skill_id: string;
    reason: string;
    depends_on: string | null;
  }>;
  skipped: Array<{ agent_id: string; skill_id: string; code: string; reason: string }>;
  scope: ConsentScope;
  fraud_types: Record<string, { label: string; statement: string }>;
}

// server/orchestrator/consent.py Consent
export interface Consent {
  id: string;
  session_id: string;
  scope: ConsentScope & { fraud_type?: string };
  granted_at: string;
  revoked_at: string | null;
}

// server/orchestrator/main.py grant_user_consent
export type GrantedConsent = Consent & { fraud_type: string };

// server/orchestrator/main.py issue_user_mandate
export interface IssuedMandate {
  mandate_id: string;
  issued_at: string;
  expires_at: string;
  grants: Record<string, string[]>;
  revoked_at: string | null;
}

// server/orchestrator/mandate.py Mandate
export interface Mandate {
  id: string;
  session_id: string;
  scope: { grants: Record<string, string[]> };
  issued_at: string;
  expires_at: string;
  signature: string;
  revoked_at: string | null;
}

// server/orchestrator/main.py start_dispatch
export interface DispatchStarted {
  started: boolean;
  agents: string[];
}

// server/orchestrator/main.py get_inbox
export interface InboxItem {
  type: "consent" | "mandate" | "police_report" | "deadline";
  title: string;
  work_id?: string;
  due_at?: string | null;
}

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
  fraud_types: Record<string, { label: string; statement: string }>;
}

// server/orchestrator/main.py _agent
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
