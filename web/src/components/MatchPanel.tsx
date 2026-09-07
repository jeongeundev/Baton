"use client";

import { fieldLabels } from "@/lib/consult-labels";
import type { ConsultMatch } from "@/types/api";

type Props = {
  match: ConsultMatch;
  selected: string[];
  onChange: (agentIds: string[]) => void;
  onConfirm: () => void;
  onCancel: () => void;
  busy: boolean;
};

// 목적을 받은 뒤, 물어볼 곳을 정하기 전에 한 번 서는 화면.
// 등록된 AI 가 수백 개가 되면 사용자가 목록에서 고를 수 없다 — 고르는 일은 허브가 능력으로
// 좁혀 주고, 사용자는 그 결과를 확인하고 조정한다. 빠진 곳과 그 이유를 함께 보여야
// "선별이 실제로 일어났다"가 화면에서 확인된다.
export default function MatchPanel({ match, selected, onChange, onConfirm, onCancel, busy }: Props) {
  const chosen = new Set(selected);

  function toggle(agentId: string): void {
    onChange(chosen.has(agentId) ? selected.filter((id) => id !== agentId) : [...selected, agentId]);
  }

  if (!match.matched) {
    return (
      <section aria-label="추천 결과" className="rounded-lg border border-amber-200 bg-amber-50 p-6">
        <h2 className="text-sm font-medium text-neutral-900">지금 네트워크로는 답할 수 없습니다</h2>
        <p className="mt-2 text-sm leading-relaxed text-neutral-700">{match.reason}</p>
        <p className="mt-3 text-xs leading-relaxed text-neutral-600">
          이 목적을 담당할 AI 가 아직 등록되지 않았습니다. 기관 콘솔에서 그 회사의 AI 를 등록하면
          같은 질문을 다시 보낼 수 있습니다.
        </p>
        <button
          type="button"
          onClick={onCancel}
          className="mt-5 rounded-lg border border-neutral-300 bg-white px-4 py-2 text-sm text-neutral-700 hover:border-neutral-400"
        >
          다시 입력
        </button>
      </section>
    );
  }

  return (
    <section aria-label="추천 결과" className="rounded-lg border border-blue-200 bg-blue-50 p-6">
      <h2 className="text-sm font-medium text-blue-900">Baton 이 이 목적을 이렇게 읽었습니다</h2>
      <p className="mt-2 text-sm leading-relaxed text-neutral-800">{match.goal}</p>
      <p className="mt-2 text-xs text-neutral-700">
        필요한 능력 · {match.capability?.name}
      </p>
      <p className="mt-1 text-xs text-neutral-500">{match.reason}</p>

      <h3 className="mt-5 text-xs font-medium text-neutral-900">
        이 능력을 가진 등록 기관 {match.recommended.length}곳
      </h3>
      <ul className="mt-2 space-y-2">
        {match.recommended.map((advisor) => {
          const on = chosen.has(advisor.agent_id);
          return (
            <li key={advisor.agent_id}>
              <button
                type="button"
                aria-pressed={on}
                onClick={() => toggle(advisor.agent_id)}
                className={`w-full rounded-lg border bg-white p-3 text-left ${
                  on ? "border-blue-500" : "border-neutral-200 hover:border-neutral-300"
                }`}
              >
                <span className="flex items-baseline justify-between gap-2">
                  <span className="text-sm font-medium text-neutral-900">{advisor.name}</span>
                  <span className="shrink-0 rounded border border-neutral-300 px-1.5 py-0.5 text-[11px] text-neutral-600">
                    {advisor.capability.can_execute ? "업무 Agent" : "상담 AI"}
                  </span>
                </span>
                <span className="mt-1 block text-xs text-neutral-500">
                  받는 정보 · {fieldLabels(advisor.accepts)}
                </span>
              </button>
            </li>
          );
        })}
      </ul>

      {match.not_recommended.length > 0 && (
        <div className="mt-4">
          <h3 className="text-xs font-medium text-neutral-600">선별되지 않은 AI</h3>
          <ul className="mt-2 space-y-1 text-xs text-neutral-500">
            {match.not_recommended.map((advisor) => (
              <li key={advisor.agent_id}>
                · {advisor.name} — {advisor.excluded_reason}
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={onConfirm}
          disabled={busy || selected.length === 0}
          className="rounded-lg bg-neutral-900 px-4 py-2.5 text-sm font-medium text-white hover:bg-neutral-700 disabled:bg-neutral-300"
        >
          {busy ? "묻는 중…" : `${selected.length}곳에 물어보기`}
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="rounded-lg border border-neutral-300 bg-white px-4 py-2.5 text-sm text-neutral-700 hover:border-neutral-400 disabled:opacity-50"
        >
          목적 다시 쓰기
        </button>
      </div>
    </section>
  );
}
