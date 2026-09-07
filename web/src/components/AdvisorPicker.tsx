"use client";

import { fieldLabels } from "@/lib/consult-labels";
import type { ConsultAdvisor } from "@/types/api";

type Props = {
  advisors: ConsultAdvisor[];
  selected: string[];
  onChange: (agentIds: string[]) => void;
  disabled?: boolean;
};

// Workspace 구성. 선택은 "이 기관에 물어봐도 된다"는 뜻이고, 그중 어디에 실제로 나가는지는
// 매 턴 라우팅이 정한다 — 그래서 여기서 실행을 약속하지 않는다.
export default function AdvisorPicker({ advisors, selected, onChange, disabled }: Props) {
  const chosen = new Set(selected);

  function toggle(agentId: string): void {
    onChange(chosen.has(agentId) ? selected.filter((id) => id !== agentId) : [...selected, agentId]);
  }

  return (
    <section aria-label="Workspace 의 금융사 AI" className="space-y-3">
      <div>
        <h2 className="text-sm font-medium text-neutral-900">내가 고른 금융사 AI</h2>
        <p className="mt-1 text-xs leading-relaxed text-neutral-600">
          고른 곳에만 질문이 나갑니다. 각 AI 는 자기 회사 상품만 보고 답합니다.
        </p>
      </div>

      {advisors.length === 0 ? (
        <p className="rounded-lg border border-neutral-200 bg-white p-4 text-xs text-neutral-600">
          등록된 상담 AI 가 없습니다.
        </p>
      ) : (
        <ul className="space-y-2">
          {advisors.map((advisor) => {
            const on = chosen.has(advisor.agent_id);
            return (
              <li key={advisor.agent_id}>
                <button
                  type="button"
                  disabled={disabled}
                  aria-pressed={on}
                  onClick={() => toggle(advisor.agent_id)}
                  className={`w-full rounded-lg border p-3 text-left disabled:opacity-50 ${
                    on ? "border-blue-500 bg-blue-50" : "border-neutral-200 bg-white hover:border-neutral-300"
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
      )}

      <p className="text-xs leading-relaxed text-neutral-500">
        아직 붙지 않은 금융사가 있다면 기관 콘솔에서 그 회사의 AI 를 등록하세요. 등록하는 즉시 이
        목록에 나타나고, 같은 질문이 그곳까지 함께 나갑니다.
      </p>
    </section>
  );
}
