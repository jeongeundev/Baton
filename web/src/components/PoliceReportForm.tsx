"use client";

import { useState } from "react";
import type { FormEvent } from "react";

import { submitReportNumber } from "@/lib/api";

export default function PoliceReportForm({
  sessionId,
  workId,
  onSubmitted,
}: {
  sessionId: string;
  workId: string;
  onSubmitted: () => void | Promise<void>;
}) {
  const [reportNumber, setReportNumber] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!reportNumber.trim() || submitting) return;
    setSubmitting(true);
    setError(null);
    void submitReportNumber(sessionId, workId, reportNumber.trim())
      .then(onSubmitted)
      .catch((caught: unknown) => {
        setError(
          caught && typeof caught === "object" && "reason" in caught && typeof caught.reason === "string"
            ? caught.reason
            : "사건접수번호를 저장하지 못했습니다",
        );
      })
      .finally(() => setSubmitting(false));
  };

  return (
    <section id={`police-report-${workId}`} tabIndex={-1} aria-labelledby={`police-report-title-${workId}`} className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
      <h2 id={`police-report-title-${workId}`} className="text-sm font-medium text-white">경찰 신고와 사건접수번호</h2>
      <div className="mt-3 space-y-2 text-sm leading-relaxed text-neutral-300">
        <p>긴급 신고는 경찰 112 또는 금융감독원 1332로 연락하세요.</p>
        <p>전기통신금융사기 통합신고대응센터 1394는 24시간 운영합니다.</p>
        <p><a href="https://www.counterscam112.go.kr" target="_blank" rel="noreferrer" className="text-blue-400 hover:text-blue-300">counterscam112.go.kr</a>에서도 신고 창구를 확인할 수 있습니다.</p>
        <p>피해 사실과 송금·이체 내역을 말하고 안내에 따라 신고하세요.</p>
      </div>
      <form onSubmit={submit} className="mt-5 space-y-3">
        <label htmlFor={`report-number-${workId}`} className="block text-sm text-neutral-300">사건접수번호</label>
        <input
          id={`report-number-${workId}`}
          value={reportNumber}
          onChange={(event) => setReportNumber(event.target.value)}
          className="w-full rounded-lg border border-neutral-800 bg-neutral-900 px-4 py-3 text-sm text-white"
        />
        {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        <button type="submit" disabled={!reportNumber.trim() || submitting} className="rounded-lg bg-white px-4 py-2 text-sm text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:bg-neutral-700 disabled:text-neutral-400">
          {submitting ? "저장 중…" : "사건접수번호 저장"}
        </button>
      </form>
    </section>
  );
}
