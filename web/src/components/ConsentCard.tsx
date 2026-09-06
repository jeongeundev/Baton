"use client";

import { useEffect, useRef, useState } from "react";

import { ApiError, getConsentCard, grantConsent, revokeConsent } from "@/lib/api";
import type { ConsentCard as ConsentCardData, ConsentStep, GrantedConsent } from "@/types/api";

// 기관명은 서버가 준 것만 쓴다 — pending step 은 아직 기관이 없고 역할만 있다
function performer(step: ConsentStep): string {
  return (step.binding === "resolved" ? step.agent_name : step.role) ?? "";
}

type Props = {
  sessionId: string;
  workflowId: string;
  approved: boolean;
  initialCard?: ConsentCardData;
  onLoaded?: (card: ConsentCardData) => void;
  onGranted?: (consent: GrantedConsent) => void;
  onRevoked?: () => void;
};

export default function ConsentCard({ sessionId, workflowId, approved, initialCard, onLoaded, onGranted, onRevoked }: Props) {
  const [card, setCard] = useState<ConsentCardData | null>(initialCard ?? null);
  const [choice, setChoice] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // 알림 대상이 바뀌어도 동의 범위를 다시 부를 이유는 없다 — 최신 콜백만 붙잡아 둔다
  const onLoadedRef = useRef(onLoaded);
  useEffect(() => { onLoadedRef.current = onLoaded; });

  useEffect(() => {
    let active = true;
    if (initialCard) {
      setCard(initialCard);
      return () => { active = false; };
    }
    setCard(null);
    setError("");
    getConsentCard(sessionId, workflowId)
      .then((result) => {
        if (!active) return;
        setCard(result);
        // 위임장 카드도 이 범위를 쓴다 — 부모가 따로 부르지 않고 여기서 받아 간다
        onLoadedRef.current?.(result);
      })
      .catch((caught: unknown) => {
        if (active) setError(caught instanceof ApiError ? caught.reason : "동의 범위를 불러오지 못했습니다");
      });
    return () => { active = false; };
  }, [initialCard, sessionId, workflowId]);

  async function approve() {
    setBusy(true);
    setError("");
    try {
      const granted = await grantConsent(sessionId, workflowId, card?.choice ? choice : null);
      onGranted?.(granted);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "동의를 처리하지 못했습니다");
    } finally {
      setBusy(false);
    }
  }

  async function revoke() {
    setBusy(true);
    setError("");
    try {
      await revokeConsent(sessionId);
      onRevoked?.();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "동의를 철회하지 못했습니다");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="rounded-lg border border-neutral-200 bg-white p-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-medium text-neutral-600">{card ? `협업 미리보기 · ${card.title}` : "협업 미리보기"}</h2>
        {approved && <span className="text-xs text-green-600">승인됨</span>}
      </div>
      {!card && !error && <p className="mt-4 text-sm text-neutral-500">동의 범위를 불러오는 중…</p>}
      {card && <div className="mt-5 space-y-6">
        <p className="text-sm leading-relaxed text-neutral-600">
          동의한 Agent 와 항목만 전달됩니다. 이 범위가 최종 실행 범위입니다.
        </p>
        <section>
          <h3 className="text-xs font-medium text-neutral-500">역할 → Agent → 전달 데이터</h3>
          <div className="mt-3 space-y-4">{card.steps.map((step) => <div key={step.step_id} className="border-l-2 border-blue-500 pl-3">
            <p className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium text-neutral-800">{step.capability_name}</span>
              <span aria-hidden className="text-neutral-400">→</span>
              <span className="text-neutral-700">{performer(step)}</span>
              {step.binding === "pending" && <>
                <span aria-hidden className="text-neutral-400">→</span>
                <span className="text-blue-600">실행 중 인증 기관 자동 확정</span>
              </>}
            </p>
            <p className="mt-2 text-xs text-neutral-500">이 Agent 에게 전달되는 항목</p>
            <ul className="mt-1 flex flex-wrap gap-2">{step.fields.map((field) => <li key={field} className="rounded border border-neutral-200 px-2 py-1 font-mono text-xs text-neutral-700">{field}</li>)}</ul>
            <details className="mt-2">
              <summary className="cursor-pointer text-xs text-neutral-500">위임 근거</summary>
              <p className="mt-2 text-sm leading-relaxed text-neutral-600">{step.reason}</p>
              <p className="mt-1 font-mono text-xs text-neutral-500">{step.step_id} · {step.capability} · {step.binding}</p>
            </details>
          </div>)}</div>
        </section>
        <section>
          <h3 className="text-xs font-medium text-neutral-500">제외된 Agent 와 사유</h3>
          {card.skipped.length === 0
            ? <p className="mt-2 text-sm text-neutral-500">제외된 Agent 없음</p>
            : <ul className="mt-2 space-y-2">{card.skipped.map((item) => <li key={item.step_id} className="text-sm text-neutral-600">{item.reason} <span className="font-mono text-xs text-neutral-500">{item.capability}</span></li>)}</ul>}
        </section>
        {!approved && <form onSubmit={(event) => { event.preventDefault(); void approve(); }} className="space-y-6">
        {card.choice && <fieldset>
          <legend className="text-xs font-medium text-neutral-500">{card.choice.question}</legend>
          <div className="mt-3 space-y-2">{Object.entries(card.choice.options).map(([value, item]) => <label key={value} className="flex cursor-pointer items-start gap-3 rounded-lg border border-neutral-200 p-3">
            <input type="radio" name="workflow-choice" value={value} checked={choice === value} onChange={() => setChoice(value)} className="mt-1" />
            <span><span className="block text-sm text-neutral-800">{item.label}</span>{item.statement && <span className="mt-1 block text-xs leading-relaxed text-neutral-600">{item.statement}</span>}</span>
          </label>)}</div>
        </fieldset>}
        <button type="submit" disabled={(!!card.choice && !choice) || busy} className="rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700 disabled:cursor-not-allowed disabled:bg-neutral-200 disabled:text-neutral-600">이 구성으로 동의</button>
        </form>}
        {approved
          && <button type="button" onClick={revoke} disabled={busy} className="text-sm text-neutral-500 hover:text-neutral-700 disabled:opacity-50">동의 철회</button>}
      </div>}
      {error && <p role="alert" className="mt-4 text-sm text-red-600">{error}</p>}
    </article>
  );
}
