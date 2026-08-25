"use client";

import { useEffect, useMemo, useState } from "react";
import type { ReactElement } from "react";

import { getStats } from "@/lib/api";
import type { AuditEvent, CompanyRequest, CompanyStats } from "@/types/api";

export default function CorpStats({
  sessionId,
  agentId,
  requests,
  events,
}: {
  sessionId: string;
  agentId: string;
  requests: CompanyRequest[];
  events: AuditEvent[];
}): ReactElement {
  const [stats, setStats] = useState<CompanyStats | null>(null);
  const statusLabels = useMemo(
    () => Object.fromEntries(requests.map((request) => [request.status, request.status_label])),
    [requests],
  );
  const relatedEventId = useMemo(() => {
    const requestWorkIds = new Set(requests.map((request) => request.work_id));
    return events.reduce((latest, event) => {
      const delegationEvent = event.type.startsWith("delegation_")
        && event.detail.agent_id === agentId;
      const workEvent = event.type === "work_updated"
        && event.work_id !== null
        && requestWorkIds.has(event.work_id);
      return delegationEvent || workEvent ? Math.max(latest, event.id) : latest;
    }, 0);
  }, [agentId, events, requests]);

  useEffect(() => {
    void getStats(sessionId, agentId).then(setStats);
  }, [agentId, relatedEventId, sessionId]);

  return (
    <section aria-labelledby="corp-stats-title" className="space-y-4">
      <h2 id="corp-stats-title" className="text-sm font-medium text-neutral-400">기관 현황</h2>
      <div className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
        <p className="text-sm text-neutral-400">이 허브를 통해 접수한 요청</p>
        <p className="mt-2 text-lg font-semibold tabular-nums text-white">{stats?.total ?? 0}</p>
        {stats?.total === 0 && (
          <p className="mt-3 text-sm text-neutral-500">아직 접수한 요청이 없습니다.</p>
        )}
      </div>
      {stats && Object.entries(stats.by_status).length > 0 && (
        <dl className="grid gap-3 sm:grid-cols-2">
          {Object.entries(stats.by_status).map(([status, count]) => (
            <div key={status} className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
              <dt className="text-sm text-neutral-400">{statusLabels[status] ?? status}</dt>
              <dd className="mt-2 text-lg font-semibold tabular-nums text-white">{count}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
