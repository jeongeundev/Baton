import AgentCard from "./AgentCard";
import NetworkWorkflows from "./NetworkWorkflows";
import type { Network } from "@/types/api";

export default function NetworkOverview({ network }: { network: Network }) {
  const uncovered = network.capabilities.filter((item) => item.agents.length === 0);

  return (
    <div className="space-y-10">
      <section>
        <h2 className="text-sm font-medium text-neutral-600">
          등록된 Agent {network.agents.length}개
        </h2>
        {/* 콘솔과 Workspace 가 같은 카드를 쓰게 해서, 여기서 본 Agent 를 그대로 고르게 한다 */}
        <ul className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {network.agents.map((agent) => (
            <li key={agent.id}>
              <AgentCard agent={agent} />
            </li>
          ))}
        </ul>
        {uncovered.length > 0 && (
          <p className="mt-3 text-xs text-amber-700">
            아직 아무 기관도 맡지 않은 능력 {uncovered.length}개 —{" "}
            {uncovered.map((item) => item.name).join(" · ")}
          </p>
        )}
      </section>

      <NetworkWorkflows workflows={network.workflows} title="이 Agent 들로 성립하는 협업 예시" />
    </div>
  );
}
