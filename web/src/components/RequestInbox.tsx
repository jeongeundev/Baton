"use client";

import { useState } from "react";
import type { ReactElement } from "react";

import { ackRequest, ApiError } from "@/lib/api";
import { needsAcknowledgement, requestStatusLabel } from "@/lib/corp-requests";
import { readString } from "@/lib/detail";
import type { AuditEvent, CompanyRequest } from "@/types/api";

import Spinner from "./Spinner";

type Props = {
  sessionId: string;
  agentId: string;
  requests: CompanyRequest[];
  events: AuditEvent[];
  onAcknowledged: () => void;
};

function blockedFields(events: AuditEvent[], agentId: string): string[] {
  return [...new Set(events.flatMap((event) => {
    if (event.type !== "field_blocked" || readString(event.detail, "agent_id") !== agentId) {
      return [];
    }
    const fields = event.detail.blocked_fields;
    return Array.isArray(fields) ? fields.filter((field): field is string => typeof field === "string") : [];
  }))];
}

function elapsedLabel(elapsedMs: number): string {
  return `${(elapsedMs / 1000).toLocaleString("ko-KR", { maximumFractionDigits: 3 })}초 (${elapsedMs.toLocaleString("ko-KR")}ms)`;
}

export default function RequestInbox({
  sessionId,
  agentId,
  requests,
  events,
  onAcknowledged,
}: Props): ReactElement {
  const [acknowledgingId, setAcknowledgingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const blocked = blockedFields(events, agentId);

  async function acknowledge(workId: string): Promise<void> {
    setAcknowledgingId(workId);
    setError(null);
    try {
      await ackRequest(sessionId, agentId, workId);
      onAcknowledged();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "접수 확인에 실패했습니다");
    } finally {
      setAcknowledgingId(null);
    }
  }

  return (
    <section aria-labelledby="request-inbox-title" className="space-y-4">
      <h2 id="request-inbox-title" className="text-sm font-medium text-neutral-600">도착한 요청</h2>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {requests.length === 0
        ? <div className="rounded-lg border border-neutral-200 bg-white p-6"><p className="text-sm text-neutral-500">아직 도착한 요청이 없습니다.</p></div>
        : requests.map((request) => (
          <article key={request.work_id} className="rounded-lg border border-neutral-200 bg-white p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <h3 className="text-sm font-medium text-neutral-900">{request.title}</h3>
              <span className="text-xs text-neutral-700">{requestStatusLabel(request)}</span>
            </div>

            <dl className="mt-4 grid gap-3 text-xs text-neutral-600 sm:grid-cols-2">
              {request.receipt_number && <div><dt className="text-neutral-500">접수번호</dt><dd className="mt-1 font-mono text-neutral-700">{request.receipt_number}</dd></div>}
              {typeof request.recommended_count === "number" && <div><dt className="text-neutral-500">돌려준 결과</dt><dd className="mt-1 text-neutral-700">상품 {request.recommended_count}건 안내</dd></div>}
              {request.elapsed_ms !== null && <div><dt className="text-neutral-500">처리 경과</dt><dd className="mt-1 tabular-nums text-neutral-700">{elapsedLabel(request.elapsed_ms)}</dd></div>}
              <div><dt className="text-neutral-500">도착 시각</dt><dd className="mt-1 text-neutral-700"><time dateTime={request.created_at}>{new Date(request.created_at).toLocaleString("ko-KR")}</time></dd></div>
              <div><dt className="text-neutral-500">갱신 시각</dt><dd className="mt-1 text-neutral-700"><time dateTime={request.updated_at}>{new Date(request.updated_at).toLocaleString("ko-KR")}</time></dd></div>
            </dl>

            <div className="mt-5">
              <h4 className="text-xs font-medium text-neutral-600">이 요청으로 전달받은 항목</h4>
              <ul className="mt-2 flex flex-wrap gap-2">
                {request.fields.map((field) => <li key={field} className="rounded border border-neutral-300 px-2 py-1 font-mono text-xs text-neutral-700">{field}</li>)}
              </ul>
            </div>

            {needsAcknowledgement(request) && (
              <button
                type="button"
                disabled={acknowledgingId !== null}
                onClick={() => void acknowledge(request.work_id)}
                className="mt-5 inline-flex items-center gap-2 rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700 disabled:cursor-not-allowed disabled:bg-neutral-200 disabled:text-neutral-600"
              >
                {acknowledgingId === request.work_id && <Spinner />}
                접수 확인
              </button>
            )}
          </article>
        ))}

      {blocked.length > 0 && (
        <section className="rounded-lg border border-red-200 bg-white p-6">
          <h3 className="text-sm font-medium text-red-600">차단된 항목</h3>
          <ul className="mt-3 flex flex-wrap gap-2">
            {blocked.map((field) => <li key={field} className="rounded border border-red-200 px-2 py-1 font-mono text-xs text-red-700">{field}</li>)}
          </ul>
        </section>
      )}
    </section>
  );
}
