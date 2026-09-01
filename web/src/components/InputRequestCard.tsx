"use client";

import { useState } from "react";

import { ApiError, resumeWork } from "@/lib/api";
import type { InputRequiredInboxItem } from "@/types/api";

export default function InputRequestCard({
  sessionId,
  item,
  onResolved,
}: {
  sessionId: string;
  item: InputRequiredInboxItem;
  onResolved: () => void | Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const respond = async (approve: boolean) => {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await resumeWork(sessionId, item.work_id, approve);
      await onResolved();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "추가 확인 응답을 보내지 못했습니다");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section id={`input-request-${item.work_id}`} tabIndex={-1} aria-labelledby={`input-request-title-${item.work_id}`} className="rounded-lg border border-blue-900/70 bg-[#141414] p-6">
      <h2 id={`input-request-title-${item.work_id}`} className="text-sm font-medium text-white">기관이 추가 확인을 요청했습니다</h2>
      <p className="mt-3 text-sm text-neutral-300">{item.agent_name}</p>
      <p className="mt-1 text-sm leading-relaxed text-neutral-400">{item.needs.purpose}</p>
      <p className="mt-4 text-xs text-neutral-500">요구한 필드</p>
      <ul className="mt-1 flex flex-wrap gap-2">{item.needs.fields.map((field) => <li key={field} className="rounded border border-neutral-800 px-2 py-1 font-mono text-xs text-neutral-300">{field}</li>)}</ul>
      {/* 입력 폼을 두지 않는 것이 이 화면의 논지다 — 값은 허브가 마이데이터로 이미 갖고 있고, 남은 판단은 추가 사용 동의뿐이다 */}
      <p className="mt-4 text-sm leading-relaxed text-neutral-300">
        입력할 것은 없습니다. 허브가 마이데이터로 이미 가진 정보이며, 동의하면 그 값만 최소화 필터를 거쳐 같은 요청에 이어 전달됩니다.
      </p>
      {error && <p role="alert" className="mt-4 text-sm text-red-400">{error}</p>}
      <div className="mt-5 flex flex-wrap items-center gap-4">
        <button type="button" onClick={() => void respond(true)} disabled={busy} className="rounded-lg bg-white px-4 py-2 text-sm font-medium text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:bg-neutral-700 disabled:text-neutral-400">추가 제공에 동의</button>
        <button type="button" onClick={() => void respond(false)} disabled={busy} className="text-sm text-neutral-500 hover:text-neutral-300 disabled:opacity-50">추가 제공 거부</button>
      </div>
      <p className="mt-3 text-xs text-neutral-500">거부해도 나머지 대응은 그대로 진행되고, 이 항목만 실패로 닫힙니다.</p>
    </section>
  );
}
