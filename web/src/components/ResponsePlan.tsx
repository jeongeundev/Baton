"use client";

import { useState } from "react";

import { getResponsePlan } from "@/lib/api";
import { brainError } from "@/lib/brain-error";

export default function ResponsePlan({
  sessionId,
  remaining,
  onRemainingChange,
}: {
  sessionId: string;
  remaining: number;
  onRemainingChange: (remaining: number) => void;
}) {
  const [plan, setPlan] = useState<string | null>(null);
  const [resultRemaining, setResultRemaining] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await getResponsePlan(sessionId);
      setPlan(result.plan);
      setResultRemaining(result.llm_calls_remaining);
      onRemainingChange(result.llm_calls_remaining);
    } catch (caught) {
      const { message, exhausted } = brainError(caught, {
        unavailable: "API 키가 없어 대응 플랜 종합 기능만 꺼져 있습니다. 나머지 대응 화면은 정상적으로 사용할 수 있습니다.",
        fallback: "대응 플랜을 불러오지 못했습니다",
      });
      setError(message);
      if (exhausted) onRemainingChange(0);
    } finally {
      setLoading(false);
    }
  };

  return (
    <section aria-labelledby="response-plan-title" className="rounded-lg border border-neutral-200 bg-white p-6">
      <h2 id="response-plan-title" className="text-sm font-medium text-neutral-600">대응 플랜</h2>
      {plan === null ? <button
        type="button"
        onClick={load}
        disabled={loading || remaining === 0}
        className="mt-4 rounded-lg bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-700 disabled:cursor-not-allowed disabled:bg-neutral-200"
      >
        {loading ? "종합 중…" : "대응 플랜 보기"}
      </button> : <div className="mt-4 space-y-2 text-sm text-neutral-700">
        {plan.split(/\r?\n/).map((line, index) => <p key={`${index}-${line}`}>{line || "\u00a0"}</p>)}
      </div>}
      {resultRemaining !== null && <p className="mt-4 text-xs tabular-nums text-neutral-600">남은 LLM 호출 {resultRemaining}회</p>}
      {error && <p className="mt-3 text-sm text-red-600" role="alert">{error}</p>}
    </section>
  );
}
