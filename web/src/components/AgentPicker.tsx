import type { NetworkAgent } from "@/types/api";

import AgentCard from "./AgentCard";

type Props = {
  agents: NetworkAgent[];
  selected: string[];
  onChange: (agentIds: string[]) => void;
};

export default function AgentPicker({ agents, selected, onChange }: Props) {
  const chosen = new Set(selected);

  function toggle(agentId: string): void {
    onChange(chosen.has(agentId) ? selected.filter((id) => id !== agentId) : [...selected, agentId]);
  }

  return (
    <section aria-label="Agent 선택" className="space-y-4">
      <div>
        <h2 className="text-sm font-medium text-neutral-900">내 Workspace 에 넣을 Agent 를 고릅니다</h2>
        {/* 선택이 곧 실행 허가로 읽히면 안 된다 — 서버가 강제하는 것은 동의 범위다 */}
        <p className="mt-1 text-sm leading-relaxed text-neutral-600">
          선택은 협업 후보를 구성합니다. 실제 전달 범위는 미리보기에서 동의할 때 확정됩니다.
        </p>
      </div>

      {agents.length === 0 ? (
        <p className="rounded-lg border border-neutral-200 bg-white p-6 text-sm text-neutral-600">
          등록된 Agent 가 없습니다. 기관 콘솔에서 Agent 를 등록하면 여기에 나타납니다.
        </p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2">
          {agents.map((agent) => (
            <li key={agent.id}>
              <AgentCard agent={agent} selected={chosen.has(agent.id)} onToggle={toggle} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
