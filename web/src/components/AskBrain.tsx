"use client";

import { FormEvent, useState } from "react";

import { askBrain } from "@/lib/api";
import { brainError } from "@/lib/brain-error";

type Exchange = { question: string; answer: string };

export default function AskBrain({
  sessionId,
  remaining,
  onRemainingChange,
}: {
  sessionId: string;
  remaining: number;
  onRemainingChange: (remaining: number) => void;
}) {
  const [question, setQuestion] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const exhausted = remaining === 0;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || loading || exhausted) return;
    setLoading(true);
    setError(null);
    try {
      const result = await askBrain(sessionId, trimmed);
      setExchanges((current) => [...current, { question: trimmed, answer: result.answer }]);
      setQuestion("");
      onRemainingChange(result.llm_calls_remaining);
    } catch (caught) {
      const { message, exhausted } = brainError(caught, {
        unavailable: "API 키가 없어 질문 기능만 꺼져 있습니다. 나머지 대응 화면은 정상적으로 사용할 수 있습니다.",
        fallback: "질문에 답하지 못했습니다",
      });
      setError(message);
      if (exhausted) onRemainingChange(0);
    } finally {
      setLoading(false);
    }
  };

  return (
    <section aria-labelledby="ask-brain-title" className="rounded-lg border border-neutral-200 bg-white p-6">
      <h2 id="ask-brain-title" className="text-sm font-medium text-neutral-600">허브에 질문</h2>
      <p className="mt-2 text-xs leading-relaxed text-neutral-500">질문은 현재 상태를 읽고 종합할 뿐 아무것도 실행하지 않습니다. 실행은 승인 2회를 지난 위임만 수행합니다.</p>
      {exchanges.length > 0 && <ol className="mt-4 space-y-4">
        {exchanges.map((exchange, index) => <li key={index} className="space-y-2 text-sm">
          <p className="text-neutral-900">나: {exchange.question}</p>
          <p className="whitespace-pre-wrap text-neutral-700">Baton: {exchange.answer}</p>
        </li>)}
      </ol>}
      <form onSubmit={submit} className="mt-4 flex gap-2">
        <label className="sr-only" htmlFor="brain-question">허브에 질문</label>
        <input
          id="brain-question"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          disabled={loading || exhausted}
          className="min-w-0 flex-1 rounded-lg border border-neutral-200 bg-neutral-50 px-4 py-3 text-sm text-neutral-900 disabled:text-neutral-500"
          placeholder="현재 대응에서 무엇이 남았나요?"
        />
        <button
          type="submit"
          disabled={loading || exhausted}
          className="rounded-lg bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-700 disabled:cursor-not-allowed disabled:bg-neutral-200"
        >질문 보내기</button>
      </form>
      {exhausted && <p className="mt-3 text-sm text-neutral-600">LLM 호출 한도를 모두 사용했습니다.</p>}
      {error && <p className="mt-3 text-sm text-red-600" role="alert">{error}</p>}
    </section>
  );
}
