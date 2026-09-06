import type { AuditEvent } from "@/types/api";

const EVENT_LABELS: Record<string, string> = {
  session_started: "세션 시작", mydata_received: "마이데이터 수신", diagnosed: "업무 진단",
  work_created: "Work 생성", work_updated: "Work 상태 갱신", agent_registered: "Agent 등록",
  agent_registration_rejected: "Agent 등록 거부", routed: "협업할 Agent 선별",
  agent_discovered: "Agent 발견", discovery_pending: "실행 중 확정될 역할",
  policy_blocked: "재공유 정책 차단", task_state_changed: "A2A Task 상태 변경",
  input_requested: "추가 정보 요구", input_rejected: "정책 밖 요구 거절",
  consent_extended: "추가 동의 승인", task_resumed: "A2A Task 재개",
  consent_granted: "착수 동의 승인", consent_revoked: "착수 동의 철회", consent_denied: "착수 동의 거부",
  field_blocked: "동의 범위 밖 필드 차단", mandate_issued: "위임장 발급", mandate_revoked: "위임장 철회",
  mandate_rejected: "위임장 거부", delegation_started: "위임 시작", delegation_succeeded: "접수 완료",
  delegation_failed: "위임 실패", relay_started: "접수번호 중계(바통)",
  deadline_basis_unreadable: "시한 기준 확인 실패", flow_failed: "협업 흐름 실패",
};

const AGENT_NAMES: Record<string, string> = {
  "bank-a": "은행A", "bank-b": "은행B", "fss-relief": "금감원 피해구제", "credit-guard": "명의보호",
};

// useEvents 가 구독할 타입 목록이자 타임라인 라벨의 유일한 출처 (server/orchestrator/audit.py)
export const EVENT_TYPES = Object.keys(EVENT_LABELS);

export function eventLabel(event: AuditEvent): string { return EVENT_LABELS[event.type] ?? event.type; }
export function agentName(agentId: string): string { return AGENT_NAMES[agentId] ?? agentId; }
export function actorLabel(actor: string): string {
  if (actor === "user") return "사용자";
  if (actor === "hub") return "허브";
  if (actor === "corp") return "기업";
  if (actor.startsWith("agent:")) return agentName(actor.slice(6));
  return actor;
}
