"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactElement } from "react";
import { readNumber, readString } from "@/lib/detail";
import { actorLabel, agentName, eventLabel } from "@/lib/event-labels";
import type { AuditEvent } from "@/types/api";

import Spinner from "./Spinner";

type Progress = {
  key: string;
  agentId: string;
  status: "진행 중" | "완료" | "실패";
  wave: number | null;
  startedId: number | null;
  elapsedMs: number | null;
  receipt: string | null;
  code: string | null;
  message: string | null;
};

const PENDING = { status: "진행 중", wave: null, startedId: null, elapsedMs: null, receipt: null, code: null, message: null } as const;

function progressRows(events: AuditEvent[]): Progress[] {
  const rows = new Map<string, Progress>();
  for (const event of events) {
    if (!event.type.startsWith("delegation_")) continue;
    const agentId = readString(event.detail, "agent_id");
    if (!agentId) continue;
    const key = event.work_id ?? agentId;
    const current = rows.get(key) ?? { key, agentId, ...PENDING };
    if (event.type === "delegation_started") rows.set(key, { ...current, wave: readNumber(event.detail, "wave"), startedId: event.id });
    if (event.type === "delegation_succeeded") rows.set(key, { ...current, status: "완료", elapsedMs: readNumber(event.detail, "elapsed_ms"), receipt: readString(event.detail, "receipt_number") });
    if (event.type === "delegation_failed") rows.set(key, { ...current, status: "실패", elapsedMs: readNumber(event.detail, "elapsed_ms"), code: readString(event.detail, "code"), message: readString(event.detail, "message") });
  }
  return [...rows.values()];
}

function entryCount(value: unknown): number { return Array.isArray(value) ? value.length : typeof value === "number" ? value : 0; }

function timeOfDay(occurredAt: string): string {
  const date = new Date(occurredAt);
  return [date.getHours(), date.getMinutes(), date.getSeconds()].map((part) => String(part).padStart(2, "0")).join(":");
}

// 서버 audit.py 가 실제로 싣는 키만 읽는다 — 없는 키를 추측하면 키가 바뀌어도 조용히 통과한다
function detailSummary(event: AuditEvent): string {
  if (event.type === "field_blocked") {
    const blocked = event.detail.blocked_fields;
    return Array.isArray(blocked) ? blocked.join(", ") : "차단 필드 기록";
  }
  if (event.type === "routed") return `선별 ${entryCount(event.detail.selected)} · 제외 ${entryCount(event.detail.skipped)}`;
  const agentId = readString(event.detail, "agent_id");
  return agentId ? agentName(agentId) : readString(event.detail, "message") ?? readString(event.detail, "reason") ?? "상세 기록됨";
}

export function ActivityPanel({ sessionId, events, connected }: { sessionId: string; events: AuditEvent[]; connected: boolean }): ReactElement {
  const receivedAt = useRef(new Map<number, number>());
  const [, setTick] = useState(0);
  const rows = useMemo(() => progressRows(events), [events]);

  useEffect(() => {
    receivedAt.current.clear();
  }, [sessionId]);

  useEffect(() => {
    const received = Date.now();
    for (const row of rows) if (row.startedId !== null && !receivedAt.current.has(row.startedId)) receivedAt.current.set(row.startedId, received);
    if (!rows.some((row) => row.status === "진행 중")) return;
    const timer = window.setInterval(() => setTick((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [rows]);

  const relays = events.filter((event) => event.type === "relay_started");
  return (
    <aside className="rounded-lg border border-neutral-800 bg-[#141414] p-6" aria-label="활동 패널">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-medium text-neutral-400">활동 패널</h2>
        {!connected && <span className="text-xs text-neutral-500">연결 끊김 — 재연결 중</span>}
      </div>
      <section className="mt-5" aria-labelledby="delegation-progress">
        <h3 id="delegation-progress" className="text-xs font-medium text-neutral-500">기관별 진행</h3>
        <div className="mt-3 space-y-3">
          {rows.length === 0 && <p className="text-sm text-neutral-500">위임을 기다리고 있습니다.</p>}
          {rows.map((row) => {
            const startedAt = row.startedId === null ? undefined : receivedAt.current.get(row.startedId);
            const elapsed = (row.status === "진행 중" && startedAt !== undefined ? Date.now() - startedAt : row.elapsedMs) ?? null;
            const relayFrom = relays
              .filter((event) => readString(event.detail, "to") === row.agentId)
              .map((event) => readString(event.detail, "from"))
              .find((from) => from !== null);
            return <div key={row.key}>
              {relayFrom && <p className="mb-3 border-l border-blue-500 pl-3 text-xs text-blue-400">{agentName(relayFrom)} → {agentName(row.agentId)} 접수번호 중계</p>}
              <div className="border-l-2 border-neutral-700 pl-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-neutral-200">{agentName(row.agentId)}</span>
                  {row.wave !== null && <span className="text-xs text-neutral-500">웨이브 {row.wave}</span>}
                  <span className={row.status === "실패" ? "text-red-400" : row.status === "완료" ? "text-green-400" : "text-blue-400"}>{row.status}</span>
                  {row.status === "진행 중" && <Spinner />}
                  {elapsed !== null && <span className="tabular-nums text-neutral-400">{(elapsed / 1000).toFixed(1)}초</span>}
                </div>
                {row.receipt && <p className="mt-1 text-xs text-neutral-400">접수번호 <span className="text-neutral-200">{row.receipt}</span></p>}
                {row.code && <p className="mt-1 text-xs text-red-400">{row.code}</p>}
                {row.message && <p className="mt-1 text-xs leading-relaxed text-red-300">{row.message}</p>}
              </div>
            </div>;
          })}
        </div>
      </section>
      <section className="mt-7 border-t border-neutral-800 pt-5" aria-labelledby="event-timeline">
        <h3 id="event-timeline" className="text-xs font-medium text-neutral-500">이벤트 타임라인</h3>
        <ol className="mt-3 space-y-3">{events.map((event) => <li key={event.id} className="animate-[fade-in_0.3s_ease-out] text-xs">
          <div className="flex items-baseline gap-2"><time className="tabular-nums text-neutral-500">{timeOfDay(event.occurred_at)}</time><span className="text-neutral-400">{actorLabel(event.actor)}</span><span className="text-neutral-200">{eventLabel(event)}</span></div>
          <p className="mt-1 pl-[4.5rem] leading-relaxed text-neutral-500">{detailSummary(event)}</p>
        </li>)}</ol>
      </section>
    </aside>
  );
}
