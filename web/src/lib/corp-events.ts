import { readString } from "@/lib/detail";
import type { AuditEvent, CompanyRequest } from "@/types/api";

// 기업 콘솔이 요청 목록·현황을 다시 읽을 시점 — 이 기관의 위임과 이 목록에 있는 Work 의 갱신만 센다
export function latestRelatedEventId(
  events: AuditEvent[],
  agentId: string | null,
  requests: CompanyRequest[],
): number {
  const requestWorkIds = new Set(requests.map((request) => request.work_id));
  return events.reduce((latest, event) => {
    const delegationEvent = agentId !== null
      && event.type.startsWith("delegation_")
      && readString(event.detail, "agent_id") === agentId;
    const workEvent = event.type === "work_updated"
      && event.work_id !== null
      && requestWorkIds.has(event.work_id);
    return delegationEvent || workEvent ? Math.max(latest, event.id) : latest;
  }, 0);
}
