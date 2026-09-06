import type { NetworkAgent } from "@/types/api";

// 기관이 자기 Agent 를 등록했다는 사실은 seed 와 구분해서 보여준다 — 심사자가 방금 등록한
// Agent 가 선택지에 오르는 것이 이 화면의 증거다.
const SESSION_REGISTERED = "이 세션에서 등록";

type Props = {
  agent: NetworkAgent;
  selected?: boolean;
  onToggle?: (agentId: string) => void;
};

export default function AgentCard({ agent, selected = false, onToggle }: Props) {
  return (
    <article
      aria-label={agent.name}
      className={`rounded-lg border bg-[#141414] p-4 ${selected ? "border-blue-600" : "border-neutral-800"}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-white">{agent.name}</p>
          {agent.institution !== null && (
            <p className="mt-1 text-xs text-neutral-500">인증 기관 · {agent.institution}</p>
          )}
        </div>
        {agent.registered_by !== "seed" && (
          <span className="shrink-0 rounded-md border border-blue-900 bg-blue-950 px-2 py-1 text-xs text-blue-300">
            {SESSION_REGISTERED}
          </span>
        )}
      </div>

      <p className="mt-3 text-xs text-neutral-500">이 Agent 가 등록한 능력</p>
      <ul className="mt-1 space-y-1">
        {agent.capabilities.map((capability) => (
          <li key={capability.id} className="text-xs text-neutral-300">
            {capability.name}
          </li>
        ))}
      </ul>

      {onToggle && (
        <button
          type="button"
          onClick={() => onToggle(agent.id)}
          className={
            selected
              ? "mt-4 w-full rounded-lg border border-neutral-700 px-3 py-2 text-sm text-neutral-300 hover:border-neutral-500"
              : "mt-4 w-full rounded-lg bg-white px-3 py-2 text-sm font-medium text-black hover:bg-neutral-200"
          }
        >
          {selected ? "선택 해제" : "내 Workspace 에 추가"}
        </button>
      )}
    </article>
  );
}
