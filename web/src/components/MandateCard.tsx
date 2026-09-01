"use client";

import { useEffect, useState } from "react";

import { ApiError, issueMandate, revokeMandate, startDispatch } from "@/lib/api";
import type { ConsentStep, IssuedMandate } from "@/types/api";

type Props = {
  sessionId: string;
  // 위임 범위의 단위는 기관이 아니라 동의한 workflow step 이다 (ADR-015)
  steps: ConsentStep[];
  // 활성 위임장 유무는 서버 inbox 가 정한다 — 화면이 감사 이벤트로 추론하지 않는다 (ADR-006)
  hasMandate: boolean;
  dispatched: boolean;
  finished?: boolean;
  expiresAt?: string | null;
  onDispatched?: () => void;
  onRevoked?: () => void;
};

function remaining(expiresAt: string, now: number): string {
  const seconds = Math.max(0, Math.ceil((new Date(expiresAt).getTime() - now) / 1000));
  const minutes = Math.floor(seconds / 60);
  return `${minutes}분 ${seconds % 60}초 남음`;
}

// 라벨은 서버가 준 capability_name·agent_name 만 쓴다 — web 이 같은 이름을 두 번 정의하지 않는다
function grantSentence(stepId: string, capability: string, steps: ConsentStep[]): string {
  const step = steps.find((item) => item.step_id === stepId);
  if (step === undefined) return `${capability} 수행을 허용`;
  const performer = step.binding === "resolved" ? step.agent_name : step.role;
  return performer === null
    ? `${step.capability_name} 수행을 허용`
    : `${performer}에게 ${step.capability_name} 수행을 허용`;
}

export default function MandateCard({ sessionId, steps, hasMandate, dispatched, finished = false, expiresAt = null, onDispatched, onRevoked }: Props) {
  const [issued, setIssued] = useState<IssuedMandate | null>(null);
  const [running, setRunning] = useState(dispatched);
  const [alreadyRunning, setAlreadyRunning] = useState(false);
  const [revoked, setRevoked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [now, setNow] = useState(() => Date.now());
  // issued 는 발급 직후 부모가 서버 상태를 다시 읽기 전까지만 쓰는 다리다
  const activeMandate = issued !== null || hasMandate;
  const activeExpiresAt = issued?.expires_at ?? expiresAt;

  useEffect(() => setRunning(dispatched), [dispatched]);
  useEffect(() => {
    if (!activeExpiresAt) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [activeExpiresAt]);

  async function approveAndDispatch() {
    setBusy(true);
    setError("");
    setRevoked(false);
    try {
      const mandate = await issueMandate(sessionId);
      setIssued(mandate);
      try {
        await startDispatch(sessionId);
      } catch (caught) {
        if (caught instanceof ApiError && caught.status === 409 && caught.code === "execution_already_started") {
          setAlreadyRunning(true);
        } else {
          throw caught;
        }
      }
      setRunning(true);
      onDispatched?.();
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 429) {
        setError("LLM 잔여 호출이 없어 실행할 수 없습니다");
      } else {
        setError(caught instanceof ApiError ? caught.reason : "위임장을 처리하지 못했습니다");
      }
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    setBusy(true);
    setError("");
    try {
      await revokeMandate(sessionId);
      setIssued(null);
      setRevoked(true);
      onRevoked?.();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "위임장을 철회하지 못했습니다");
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
          <ul className="mt-2 space-y-2">{(issued === null ? steps.map((step) => [step.step_id, step.capability] as const) : Object.entries(issued.grants)).map(([stepId, capability]) => <li key={stepId} className="text-sm text-neutral-300">{grantSentence(stepId, capability, steps)}</li>)}</ul>
        </section>
        {activeExpiresAt && <p className="text-sm text-neutral-400">만료 <time className="text-neutral-200">{activeExpiresAt}</time> · <span className="tabular-nums">{remaining(activeExpiresAt, now)}</span></p>}
        {!activeMandate && <p className="text-sm text-neutral-500">승인 시 서버가 만료 시각을 발급합니다.</p>}
        <div className="space-y-1 text-sm text-neutral-400">
          <p>위임장은 언제든 철회할 수 있습니다.</p>
          <p className="text-neutral-200">위임장 없이는 어떤 신청도 나가지 않습니다.</p>
        </div>
        {!activeMandate && !running && !finished && <button type="button" onClick={() => { void approveAndDispatch(); }} disabled={busy} className="rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200 disabled:opacity-50">위임장 승인하고 신청 제출</button>}
        {activeMandate && <button type="button" onClick={() => { void revoke(); }} disabled={busy} className="block text-sm text-neutral-500 hover:text-neutral-300 disabled:opacity-50">위임장 철회</button>}
        {revoked && <p className="text-sm text-neutral-400">위임장이 철회되었습니다.</p>}
        {alreadyRunning && <p className="text-sm text-blue-400">이미 실행 중</p>}
        {running && !alreadyRunning && !finished && <p className="text-sm text-blue-400">선별된 기관에 신청을 제출하고 있습니다.</p>}
      </div>
      {error && <p role="alert" className="mt-4 text-sm text-red-400">{error}</p>}
    </article>
  );
}
