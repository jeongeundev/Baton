"use client";

import { useEffect, useMemo, useState } from "react";
import type { ReactElement } from "react";

import { ApiError, getStats } from "@/lib/api";
import { latestRelatedEventId } from "@/lib/corp-events";
import { isFiling } from "@/lib/corp-requests";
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
  const [error, setError] = useState<string | null>(null);
  // 서버는 같은 상태에도 result_type 별로 다른 라벨을 준다(_work) — 상태 코드의 라벨은 접수 요청의 것이다
  const statusLabels = useMemo(() => {
    const labels: Record<string, string> = {};
    for (const request of requests) {
      if (isFiling(request) || !(request.status in labels)) {
        labels[request.status] = request.status_label;
      }
    }
    return labels;
  }, [requests]);
  const relatedEventId = useMemo(
    () => latestRelatedEventId(events, agentId, requests),
    [agentId, events, requests],
  );

  useEffect(() => {
    let active = true;
    setError(null);
    void getStats(sessionId, agentId)
      .then((next) => {
        if (active) setStats(next);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        setStats(null);
        setError(caught instanceof ApiError ? caught.reason : "현황을 불러오지 못했습니다");
      });
    return () => {
      active = false;
    };
  }, [agentId, relatedEventId, sessionId]);

  return (
    <section aria-labelledby="corp-stats-title" className="space-y-4">
      <h2 id="corp-stats-title" className="text-sm font-medium text-neutral-600">기관 현황</h2>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      <div className="rounded-lg border border-neutral-200 bg-white p-6">
        <p className="text-sm text-neutral-600">이 허브를 통해 접수한 요청</p>
        <p className="mt-2 text-lg font-semibold tabular-nums text-neutral-900">{stats ? stats.total : "—"}</p>
        {stats?.total === 0 && (
          <p className="mt-3 text-sm text-neutral-500">아직 접수한 요청이 없습니다.</p>
        )}
      </div>
      {stats && Object.entries(stats.by_status).length > 0 && (
        <dl className="grid gap-3 sm:grid-cols-2">
          {Object.entries(stats.by_status).map(([status, count]) => (
            <div key={status} className="rounded-lg border border-neutral-200 bg-white p-6">
              <dt className="text-sm text-neutral-600">{statusLabels[status] ?? status}</dt>
              <dd className="mt-2 text-lg font-semibold tabular-nums text-neutral-900">{count}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
