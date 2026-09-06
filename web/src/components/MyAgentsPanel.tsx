import type { NetworkAgent } from "@/types/api";

type Props = {
  agents: NetworkAgent[];
  selected: string[];
  // 동의한 뒤에는 실행 범위가 서버에 확정돼 있다 — 화면에서 빼도 되돌릴 수 없으므로 잠근다
  locked: boolean;
  onRemove: (agentId: string) => void;
};

export default function MyAgentsPanel({ agents, selected, locked, onRemove }: Props) {
  const byId = new Map(agents.map((agent) => [agent.id, agent]));
  const chosen = selected.map((id) => byId.get(id)).filter((agent): agent is NetworkAgent => agent !== undefined);

  return (
    <section aria-label="내 Workspace 의 Agent" className="rounded-lg border border-neutral-800 bg-[#141414] p-4">
      <h2 className="text-sm font-medium text-neutral-400">
        내 Workspace 의 Agent <span className="tabular-nums text-neutral-500">{chosen.length}</span>
      </h2>

      {chosen.length === 0 ? (
        <p className="mt-3 text-xs leading-relaxed text-neutral-500">
          아직 고른 Agent 가 없습니다.
        </p>
      ) : (
        <ul className="mt-3 space-y-2">
          {chosen.map((agent) => (
            <li key={agent.id} className="flex items-center justify-between gap-2">
              <span className="text-xs text-neutral-200">{agent.name}</span>
              {!locked && (
                <button
                  type="button"
                  aria-label={`${agent.name} 선택 해제`}
                  onClick={() => onRemove(agent.id)}
                  className="shrink-0 text-xs text-neutral-500 hover:text-neutral-300"
                >
                  빼기
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {locked && chosen.length > 0 && (
        <p className="mt-3 text-xs leading-relaxed text-neutral-500">
          이 구성은 동의로 확정됐습니다. 바꾸려면 동의를 철회하세요.
        </p>
      )}
    </section>
  );
}
