"use client";

import { useEffect, useState } from "react";

import { agentName } from "@/lib/event-labels";
import * as api from "@/lib/api";
import { useEvents } from "@/lib/useEvents";
import type { IssuedMandate } from "@/types/api";

type Props = {
  sessionId: string;
  grants: Record<string, string[]>;
  dispatched: boolean;
  finished?: boolean;
  onDispatched?: () => void;
  onRevoked?: () => void;
};

function remaining(expiresAt: string, now: number): string {
  const seconds = Math.max(0, Math.ceil((new Date(expiresAt).getTime() - now) / 1000));
  const minutes = Math.floor(seconds / 60);
  return `${minutes}분 ${seconds % 60}초 남음`;
}

const ACTION_LABELS: Record<string, string> = {
  file_relief_claim: "피해구제 신청 접수",
  draft_relief_application: "피해구제 신청서 초안 작성",
  register_identity_theft_block: "명의도용 차단 등록",
  suspend_fraud_account: "사기이용계좌 지급정지 요청",
};

export default function MandateCard({ sessionId, grants, dispatched, finished = false, onDispatched, onRevoked }: Props) {
  const { events } = useEvents(sessionId);
  const [issued, setIssued] = useState<IssuedMandate | null>(null);
  const [running, setRunning] = useState(dispatched);
  const [alreadyRunning, setAlreadyRunning] = useState(false);
  const [revoked, setRevoked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [now, setNow] = useState(() => Date.now());
  const mandateEvent = [...events].reverse().find((event) => event.type === "mandate_issued");
  const restoredExpiresAt = typeof mandateEvent?.detail.expires_at === "string" ? mandateEvent.detail.expires_at : null;
  const expiresAt = issued?.expires_at ?? restoredExpiresAt;
  const hasMandate = issued !== null || restoredExpiresAt !== null;

  useEffect(() => setRunning(dispatched), [dispatched]);
  useEffect(() => {
    if (!expiresAt) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [expiresAt]);

  async function approveAndDispatch() {
    setBusy(true);
    setError("");
    try {
      const mandate = await api.issueMandate(sessionId);
      setIssued(mandate);
      try {
        await api.startDispatch(sessionId);
      } catch (caught) {
        if (caught instanceof api.ApiError && caught.status === 409 && caught.code === "execution_already_started") {
          setAlreadyRunning(true);
        } else {
          throw caught;
        }
      }
      setRunning(true);
      onDispatched?.();
    } catch (caught) {
      if (caught instanceof api.ApiError && caught.status === 429) {
        setError("LLM 잔여 호출이 없어 실행할 수 없습니다");
      } else {
        setError(caught instanceof api.ApiError ? caught.reason : "위임장을 처리하지 못했습니다");
      }
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    setBusy(true);
    setError("");
    try {
      await api.revokeMandate(sessionId);
      setRevoked(true);
      onRevoked?.();
    } catch (caught) {
      setError(caught instanceof api.ApiError ? caught.reason : "위임장을 철회하지 못했습니다");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-medium text-neutral-400">승인 ② · 신청 제출 위임장</h2>
        {(running || finished) && <span className="text-xs text-blue-400">{finished ? "실행 완료" : "실행 중"}</span>}
      </div>
      <div className="mt-5 space-y-5">
        <section>
          <h3 className="text-xs font-medium text-neutral-500">위임 범위</h3>
          <ul className="mt-2 space-y-2">{Object.entries(issued?.grants ?? grants).map(([agentId, actions]) => actions.map((action) => <li key={`${agentId}:${action}`} className="text-sm text-neutral-300">{agentName(agentId)}에게 {ACTION_LABELS[action] ?? action} 수행을 허용</li>))}</ul>
        </section>
        {expiresAt
          ? <p className="text-sm text-neutral-400">만료 <time className="text-neutral-200">{expiresAt}</time> · <span className="tabular-nums">{remaining(expiresAt, now)}</span></p>
          : <p className="text-sm text-neutral-500">승인 시 서버가 만료 시각을 발급합니다.</p>}
        <div className="space-y-1 text-sm text-neutral-400">
          <p>위임장은 언제든 철회할 수 있습니다.</p>
          <p className="text-neutral-200">위임장 없이는 어떤 신청도 나가지 않습니다.</p>
        </div>
        {!running && !finished && !hasMandate && !revoked && <button type="button" onClick={() => { void approveAndDispatch(); }} disabled={busy} className="rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200 disabled:opacity-50">위임장 승인하고 신청 제출</button>}
        {(hasMandate || dispatched) && !revoked && <button type="button" onClick={() => { void revoke(); }} disabled={busy} className="block text-sm text-neutral-500 hover:text-neutral-300 disabled:opacity-50">위임장 철회</button>}
        {revoked && <p className="text-sm text-neutral-400">위임장이 철회되었습니다.</p>}
        {alreadyRunning && <p className="text-sm text-blue-400">이미 실행 중</p>}
        {running && !alreadyRunning && !finished && <p className="text-sm text-blue-400">선별된 기관에 신청을 제출하고 있습니다.</p>}
      </div>
      {error && <p role="alert" className="mt-4 text-sm text-red-400">{error}</p>}
    </article>
  );
}
