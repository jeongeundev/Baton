import Link from "next/link";

import AgentCard from "./AgentCard";
import type { Network, NetworkStep, NetworkWorkflow } from "@/types/api";

// 릴레이인지 병렬인지는 step 의 bind·depends_on 이 이미 말한다 — 화면이 따로 정하지 않는다
function handoff(step: NetworkStep): string | null {
  if (step.bind === "from_reply") return "앞 Agent 의 응답을 이어받아 실행";
  if (step.depends_on !== null) return "앞 Agent 의 접수를 근거로 실행";
  return null;
}

function AgentChip({ name }: { name: string }) {
  return (
    <span className="rounded-md border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs text-neutral-300">
      {name}
    </span>
  );
}

function WorkflowCard({ workflow }: { workflow: NetworkWorkflow }) {
  return (
    <article
      aria-label={workflow.title}
      className="rounded-lg border border-neutral-800 bg-[#141414] p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-sm font-medium text-white">{workflow.title}</h3>
        <span
          className={
            workflow.executable
              ? "rounded-md border border-emerald-900 bg-emerald-950 px-2 py-1 text-xs text-emerald-300"
              : "rounded-md border border-amber-900 bg-amber-950 px-2 py-1 text-xs text-amber-300"
          }
        >
          {workflow.executable ? "실행 가능" : "실행 불가"}
        </span>
      </div>

      <ol className="mt-4 space-y-3">
        {workflow.steps.map((step) => (
          <li key={step.step_id} className="border-l-2 border-neutral-800 pl-3">
            <div className="flex flex-wrap items-center gap-2">
              <span aria-hidden="true" className={step.covered ? "text-emerald-400" : "text-amber-400"}>
                {step.covered ? "●" : "○"}
              </span>
              <span className="text-sm text-neutral-200">{step.capability_name}</span>
              {step.agents.map((agent) => <AgentChip key={agent.id} name={agent.name} />)}
            </div>
            {handoff(step) && (
              <p className="mt-1 text-xs text-blue-400">↳ {handoff(step)}</p>
            )}
            {!step.covered && (
              <p className="mt-1 text-xs text-amber-300">
                이 역할을 맡도록 등록된 Agent 가 없습니다
              </p>
            )}
          </li>
        ))}
      </ol>
    </article>
  );
}

export default function NetworkOverview({ network }: { network: Network }) {
  const uncovered = network.capabilities.filter((item) => item.agents.length === 0);

  return (
    <div className="space-y-10">
      <section className="max-w-3xl space-y-3">
        <p className="text-sm font-medium text-blue-400">Baton</p>
        <h1 className="text-2xl font-semibold text-white">금융기관 Agent 디렉토리</h1>
        <p className="text-sm leading-relaxed text-neutral-300">
          각 금융기관이 자기 Agent 를 등록하고 능력을 선언합니다. 사용자는 필요한 Agent 를 골라
          하나의 업무를 함께 처리하게 합니다.
        </p>
      </section>

      <section>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-medium text-neutral-400">
            등록된 Agent {network.agents.length}개
          </h2>
          <Link href="/corp" className="text-sm text-blue-400 hover:text-blue-300">
            기관으로 Agent 등록하기 →
          </Link>
        </div>
        {/* 디렉토리와 Workspace 가 같은 카드를 쓰게 해서, 여기서 본 Agent 를 그대로 고르게 한다 */}
        <ul className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {network.agents.map((agent) => (
            <li key={agent.id}>
              <AgentCard agent={agent} />
            </li>
          ))}
        </ul>
        {uncovered.length > 0 && (
          <p className="mt-3 text-xs text-amber-300">
            아직 아무 기관도 맡지 않은 능력 {uncovered.length}개 —{" "}
            {uncovered.map((item) => item.name).join(" · ")}
          </p>
        )}
      </section>

      <section>
        <h2 className="text-sm font-medium text-neutral-400">이 Agent 들로 성립하는 협업 예시</h2>
        <div className="mt-3 grid gap-4 lg:grid-cols-2">
          {network.workflows.map((workflow) => (
            <WorkflowCard key={workflow.id} workflow={workflow} />
          ))}
        </div>
      </section>
    </div>
  );
}
