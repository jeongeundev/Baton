"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactElement } from "react";
import { readNumber, readString, readStrings } from "@/lib/detail";
import { actorLabel, agentName, eventLabel } from "@/lib/event-labels";
import type { AuditEvent } from "@/types/api";

import Spinner from "./Spinner";

type Progress = {
  key: string;
  agentId: string;
  stepId: string | null;
  status: "진행 중" | "추가 확인 대기" | "완료" | "실패";
  wave: number | null;
  startedId: number | null;
  elapsedMs: number | null;
  receipt: string | null;
  code: string | null;
  message: string | null;
};

const PENDING = { stepId: null, status: "진행 중", wave: null, startedId: null, elapsedMs: null, receipt: null, code: null, message: null } as const;

// input_requested·input_rejected 는 delegation_* 이 아니지만 그 위임을 세워둔다 — 없으면 영원히 "진행 중"으로 남는다
const PROGRESS_TYPES = ["delegation_started", "delegation_succeeded", "delegation_failed", "input_requested", "input_rejected"];

function progressRows(events: AuditEvent[]): Progress[] {
  const rows = new Map<string, Progress>();
  for (const event of events) {
    if (!PROGRESS_TYPES.includes(event.type)) continue;
    const agentId = readString(event.detail, "agent_id");
    if (!agentId) continue;
    const key = event.work_id ?? agentId;
    const current = rows.get(key) ?? { key, agentId, ...PENDING };
    if (event.type === "delegation_started") rows.set(key, { ...current, stepId: readString(event.detail, "step_id"), wave: readNumber(event.detail, "wave"), startedId: event.id });
    // 재개될 때까지 시계를 멈춘다. 재개 경로의 delegation_succeeded 에는 elapsed_ms 가 없다 (dispatch.py)
    if (event.type === "input_requested") rows.set(key, { ...current, status: "추가 확인 대기", startedId: null });
    // 정책 밖 요구는 delegation_failed 없이 Work 를 FAILED 로 닫는다 (dispatch.py) — 사유는 code 가 아니라 reason 으로 온다
    if (event.type === "input_rejected") rows.set(key, { ...current, status: "실패", startedId: null, message: readString(event.detail, "reason") });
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

function keyCount(value: unknown): number {
  return value !== null && typeof value === "object" && !Array.isArray(value) ? Object.keys(value).length : 0;
}

function leafCount(value: unknown): number {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? Object.values(value).reduce<number>((sum, item) => sum + entryCount(item), 0)
    : entryCount(value);
}

const FROM_REPLY = "from_reply:";

// 서버 audit.py 가 실제로 싣는 키만 읽는다 — 없는 키를 추측하면 키가 바뀌어도 조용히 통과한다
function detailSummary(event: AuditEvent): string {
  const detail = event.detail;
  const agentId = readString(detail, "agent_id");
  const who = agentId === null ? "" : agentName(agentId);
  switch (event.type) {
    case "session_started":
      return `수신 필드 ${leafCount(detail.received_fields)}개`;
    case "mydata_received":
      return `${readString(detail, "institution_name") ?? "마이데이터"} · 계좌 ${readNumber(detail, "account_count") ?? 0}개 · 거래 ${readNumber(detail, "transaction_count") ?? 0}건`;
    // 허브의 감사 기록은 카드 공통 계약만 싣는다 — 신호·기준선은 workflow 소관이라 여기 없다
    case "diagnosed":
      return `${readString(detail, "workflow_id") ?? ""} · ${readString(detail, "summary") ?? ""}`;
    case "work_created":
      return readString(detail, "title") ?? readString(detail, "kind") ?? "";
    case "work_updated":
      return `${readString(detail, "from") ?? ""} → ${readString(detail, "to") ?? ""}`;
    case "agent_registered":
      return `${who} · ${readStrings(detail, "skills").join(", ")}`;
    case "routed":
      return `확정 ${entryCount(detail.resolved)} · 미결 ${entryCount(detail.pending)} · 제외 ${entryCount(detail.skipped)}`;
    // 기관명이 코드에 박힌 게 아니라 앞 step 응답에서 나왔다는 사실이 이 한 줄의 요지다
    case "agent_discovered": {
      const boundBy = readString(detail, "bound_by") ?? "";
      return boundBy.startsWith(FROM_REPLY) ? `${who} — ${boundBy.slice(FROM_REPLY.length)} 응답값으로 실행 중 확정` : `${who} — ${boundBy}`;
    }
    case "discovery_pending":
      return `${readString(detail, "role") ?? ""} — ${readString(detail, "depends_on") ?? ""} 응답 뒤 확정`;
    case "policy_blocked":
      return `${readString(detail, "field") ?? ""} 재공유 미선언 — ${readString(detail, "from_step") ?? ""} → ${readString(detail, "to_step") ?? ""}`;
    case "task_state_changed":
      return `${who} · ${readString(detail, "state") ?? ""}`;
    // 요구와 재개가 같은 a2a_task_id 를 이고 있다는 것이 A2A 를 단발 RPC 로 쓰지 않았다는 화면상 증거다
    case "input_requested":
      return `${who} — ${readStrings(detail, "fields").join(", ")} 추가 요구 · A2A task ${readString(detail, "a2a_task_id") ?? ""}`;
    case "input_rejected":
      return `${who} — 요구 ${readStrings(detail, "requested").join(", ")} · 정책 허용 ${readStrings(detail, "allowed").join(", ")}`;
    case "consent_extended":
      return `${who} — ${readStrings(detail, "added_fields").join(", ")} 추가 제공 승인`;
    case "task_resumed":
      return `${who} — ${readStrings(detail, "fields").join(", ")} 전달, 같은 A2A task ${readString(detail, "a2a_task_id") ?? ""} 재개`;
    case "consent_granted":
      return `step ${entryCount(detail.steps)}개 · 필드 ${leafCount(detail.fields)}개`;
    case "consent_revoked":
      return `step ${entryCount(detail.steps)}개`;
    case "mandate_issued": {
      const expires = readString(detail, "expires_at");
      return `위임 ${keyCount(detail.grants)}건${expires === null ? "" : ` · 만료 ${timeOfDay(expires)}`}`;
    }
    case "field_blocked":
      return `${who} — ${readStrings(detail, "blocked_fields").join(", ")} 차단`;
    case "delegation_started":
      return `${who} · 전달 필드 ${entryCount(detail.fields)}개`;
    case "delegation_succeeded": {
      const receipt = readString(detail, "receipt_number");
      return receipt === null ? who : `${who} · 접수번호 ${receipt}`;
    }
    case "relay_started":
      return `${readString(detail, "from_step") ?? ""} → ${readString(detail, "to_step") ?? ""} · ${readStrings(detail, "carried").join(", ")}`;
    default:
      return agentId !== null ? who : readString(detail, "message") ?? readString(detail, "reason") ?? "상세 기록됨";
  }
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
  // 중계는 step 사이에서 일어난다 — 출발 기관은 그 step 을 맡은 위임 행에서만 알 수 있다
  const agentOfStep = new Map(rows.flatMap((row) => (row.stepId === null ? [] : [[row.stepId, row.agentId] as const])));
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
              .filter((event) => row.stepId !== null && readString(event.detail, "to_step") === row.stepId)
              .map((event) => agentOfStep.get(readString(event.detail, "from_step") ?? ""))
              .find((from) => from !== undefined);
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
