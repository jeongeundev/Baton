"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactElement } from "react";
import { actorLabel, agentName, eventLabel } from "@/lib/event-labels";
import { useEvents } from "@/lib/useEvents";
import type { AuditEvent } from "@/types/api";

type Progress = { key: string; agentId: string; wave?: number; status: "진행 중" | "완료" | "실패"; startedId?: number; elapsedMs?: number; receipt?: string; code?: string; message?: string };
const text = (event: AuditEvent, key: string) => typeof event.detail[key] === "string" ? event.detail[key] as string : undefined;
const number = (event: AuditEvent, key: string) => typeof event.detail[key] === "number" ? event.detail[key] as number : undefined;

function progressRows(events: AuditEvent[]): Progress[] {
  const rows = new Map<string, Progress>();
  for (const event of events) {
    if (!event.type.startsWith("delegation_")) continue;
    const agentId = text(event, "agent_id");
    if (!agentId) continue;
    const key = event.work_id ?? agentId;
    const current = rows.get(key) ?? { key, agentId, status: "진행 중" };
    if (event.type === "delegation_started") rows.set(key, { ...current, wave: number(event, "wave"), startedId: event.id });
    if (event.type === "delegation_succeeded") rows.set(key, { ...current, status: "완료", elapsedMs: number(event, "elapsed_ms"), receipt: text(event, "receipt_number") });
    if (event.type === "delegation_failed") rows.set(key, { ...current, status: "실패", elapsedMs: number(event, "elapsed_ms"), code: text(event, "code"), message: text(event, "message") });
  }
  return [...rows.values()];
}

function count(value: unknown): number { return Array.isArray(value) ? value.length : typeof value === "number" ? value : 0; }
function clock(occurredAt: string): string {
  const date = new Date(occurredAt);
  return [date.getHours(), date.getMinutes(), date.getSeconds()].map((part) => String(part).padStart(2, "0")).join(":");
}
function summary(event: AuditEvent): string {
  if (event.type === "field_blocked") {
    const fields = event.detail.fields ?? event.detail.blocked_fields ?? event.detail.field;
    return Array.isArray(fields) ? fields.join(", ") : typeof fields === "string" ? fields : "차단 필드 기록";
  }
  if (event.type === "routed") return `선별 ${count(event.detail.selected ?? event.detail.selected_agents)} · 제외 ${count(event.detail.excluded ?? event.detail.skipped)}`;
  const agentId = text(event, "agent_id");
  return agentId ? agentName(agentId) : text(event, "message") ?? text(event, "reason") ?? "상세 기록됨";
}

type EventFeed = { events: AuditEvent[]; connected: boolean };

export function ActivityPanel({ sessionId, eventFeed }: { sessionId: string; eventFeed?: EventFeed }): ReactElement {
  if (eventFeed) return <ActivityPanelView sessionId={sessionId} {...eventFeed} />;
  return <LiveActivityPanel sessionId={sessionId} />;
}

function LiveActivityPanel({ sessionId }: { sessionId: string }) {
  const { events, connected } = useEvents(sessionId);
  return <ActivityPanelView sessionId={sessionId} events={events} connected={connected} />;
}

function ActivityPanelView({ sessionId, events, connected }: { sessionId: string } & EventFeed): ReactElement {
  const receivedAt = useRef(new Map<number, number>());
  const [, setTick] = useState(0);
  const rows = useMemo(() => progressRows(events), [events]);

  useEffect(() => {
    receivedAt.current.clear();
  }, [sessionId]);

  useEffect(() => {
    const received = Date.now();
    for (const row of rows) if (row.startedId !== undefined && !receivedAt.current.has(row.startedId)) receivedAt.current.set(row.startedId, received);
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
          {rows.map((row, index) => {
            const startedAt = row.startedId === undefined ? undefined : receivedAt.current.get(row.startedId);
            const elapsed = row.status === "진행 중" && startedAt !== undefined ? Date.now() - startedAt : row.elapsedMs;
            const relay = relays.find((event) => text(event, "to") === row.agentId);
            return <div key={row.key}>
              {index > 0 && relay && <p className="mb-3 border-l border-blue-500 pl-3 text-xs text-blue-400">{agentName(text(relay, "from") ?? "bank-a")} → {agentName(row.agentId)} 접수번호 중계</p>}
              <div className="border-l-2 border-neutral-700 pl-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-neutral-200">{agentName(row.agentId)}</span>
                  {row.wave !== undefined && <span className="text-xs text-neutral-500">웨이브 {row.wave}</span>}
                  <span className={row.status === "실패" ? "text-red-400" : row.status === "완료" ? "text-green-400" : "text-blue-400"}>{row.status}</span>
                  {row.status === "진행 중" && <span aria-label="진행 중" className="size-3 animate-spin rounded-full border border-neutral-700 border-t-blue-500" />}
                  {elapsed !== undefined && <span className="tabular-nums text-neutral-400">{(elapsed / 1000).toFixed(1)}초</span>}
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
          <div className="flex items-baseline gap-2"><time className="tabular-nums text-neutral-500">{clock(event.occurred_at)}</time><span className="text-neutral-400">{actorLabel(event.actor)}</span><span className="text-neutral-200">{eventLabel(event)}</span></div>
          <p className="mt-1 pl-[4.5rem] leading-relaxed text-neutral-500">{summary(event)}</p>
        </li>)}</ol>
      </section>
    </aside>
  );
}
