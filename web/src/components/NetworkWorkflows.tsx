import type { NetworkStep, NetworkWorkflow } from "@/types/api";

// 릴레이인지 병렬인지는 step 의 bind·depends_on 이 이미 말한다 — 화면이 따로 정하지 않는다
function handoff(step: NetworkStep): string | null {
  if (step.bind === "from_reply") return "앞 Agent 의 응답을 이어받아 실행";
  if (step.depends_on !== null) return "앞 Agent 의 접수를 근거로 실행";
  return null;
}

function AgentChip({ name }: { name: string }) {
  return (
    <span className="rounded-md border border-neutral-300 bg-neutral-50 px-2 py-1 text-xs text-neutral-700">
      {name}
    </span>
  );
}

function WorkflowCard({ workflow }: { workflow: NetworkWorkflow }) {
  return (
    <article
      aria-label={workflow.title}
      className="rounded-lg border border-neutral-200 bg-white p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-sm font-medium text-neutral-900">{workflow.title}</h3>
        <span
          className={
            workflow.executable
              ? "rounded-md border border-emerald-200 bg-emerald-50 px-2 py-1 text-xs text-emerald-700"
              : "rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-xs text-amber-700"
          }
        >
          {workflow.executable ? "실행 가능" : "실행 불가"}
        </span>
      </div>

      <ol className="mt-4 space-y-3">
        {workflow.steps.map((step) => (
          <li key={step.step_id} className="border-l-2 border-neutral-200 pl-3">
            <div className="flex flex-wrap items-center gap-2">
              <span aria-hidden="true" className={step.covered ? "text-emerald-600" : "text-amber-600"}>
                {step.covered ? "●" : "○"}
              </span>
              <span className="text-sm text-neutral-800">{step.capability_name}</span>
              {step.agents.map((agent) => <AgentChip key={agent.id} name={agent.name} />)}
            </div>
            {handoff(step) && (
              <p className="mt-1 text-xs text-blue-600">↳ {handoff(step)}</p>
            )}
            {!step.covered && (
              <p className="mt-1 text-xs text-amber-700">
                이 역할을 맡도록 등록된 Agent 가 없습니다
              </p>
            )}
          </li>
        ))}
      </ol>
    </article>
  );
}

// 콘솔 랜딩(등록 전)과 콘솔 현황(등록 후) 둘 다 이 목록을 쓴다 — 등록으로 빈 자리가 채워지고
// 업무가 실행 가능으로 바뀌는 것이 기관에게 등록의 결과다.
export default function NetworkWorkflows({
  workflows,
  title,
}: {
  workflows: NetworkWorkflow[];
  title: string;
}) {
  return (
    <section>
      <h2 className="text-sm font-medium text-neutral-600">{title}</h2>
      <div className="mt-3 grid gap-4 lg:grid-cols-2">
        {workflows.map((workflow) => (
          <WorkflowCard key={workflow.id} workflow={workflow} />
        ))}
      </div>
    </section>
  );
}
