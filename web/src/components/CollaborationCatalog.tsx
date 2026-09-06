import type { DiagnosedCard, NetworkStep, NetworkWorkflow } from "@/types/api";

import DiagnosisCard from "./DiagnosisCard";

// 릴레이인지 병렬인지는 step 의 bind·depends_on 이 이미 말한다 — 화면이 따로 정하지 않는다
function handoff(step: NetworkStep): string | null {
  if (step.bind === "from_reply") return "앞 Agent 의 응답을 이어받아 실행";
  if (step.depends_on !== null) return "앞 Agent 의 접수를 근거로 실행";
  return null;
}

type Role = {
  step: NetworkStep;
  // 이 역할을 맡을, 내가 고른 Agent. 없으면 조합이 아직 이 협업을 채우지 못한다.
  mine: { id: string; name: string } | null;
};

function rolesOf(workflow: NetworkWorkflow, chosen: Set<string>): Role[] {
  return workflow.steps.map((step) => ({
    step,
    mine: step.agents.find((agent) => chosen.has(agent.id)) ?? null,
  }));
}

function RoleChain({ roles }: { roles: Role[] }) {
  return (
    <ol aria-label="Agent 와 역할" className="space-y-2">
      {roles.map(({ step, mine }) => (
        <li key={step.step_id} className="border-l-2 border-neutral-200 pl-3">
          {/* 긴 기관명이 줄바꿈되면 화살표와 역할이 흩어진다 — 칩과 역할을 각자 한 줄로 둔다 */}
          <div>
            {mine === null ? (
              <span className="inline-block rounded-md border border-dashed border-amber-300 px-2 py-1 text-xs text-amber-700">
                맡을 Agent 없음
              </span>
            ) : (
              <span className="inline-block rounded-md border border-blue-300 bg-blue-50 px-2 py-1 text-xs text-blue-800">
                {mine.name}
              </span>
            )}
          </div>
          <p className="mt-1 flex items-baseline gap-2">
            <span aria-hidden="true" className="text-neutral-400">→</span>
            <span className="text-sm text-neutral-800">{step.capability_name}</span>
          </p>
          {handoff(step) !== null && (
            <p className="mt-1 text-xs text-blue-600">{`↳ ${handoff(step)}`}</p>
          )}
          {mine === null && (
            <p className="mt-1 text-xs text-amber-700">
              {step.agents.length === 0
                ? `«${step.capability_name}» 역할을 맡도록 등록된 Agent 가 없습니다 — 기관이 이 능력을 등록하면 채워집니다`
                : `${step.agents.map((agent) => agent.name).join(" · ")} 를 내 Workspace 에 추가하면 이 역할이 채워집니다`}
            </p>
          )}
        </li>
      ))}
    </ol>
  );
}

type Props = {
  workflows: NetworkWorkflow[];
  cards: DiagnosedCard[];
  selected: string[];
  onPreview: (workflowId: string) => void;
};

export default function CollaborationCatalog({ workflows, cards, selected, onPreview }: Props) {
  const chosen = new Set(selected);
  const cardOf = new Map(cards.map((item) => [item.card.workflow_id, item]));

  return (
    <section aria-label="가능한 협업" className="space-y-4">
      <div>
        <h2 className="text-sm font-medium text-neutral-900">내 Agent 조합으로 성립하는 협업</h2>
        <p className="mt-1 text-sm leading-relaxed text-neutral-600">
          {selected.length === 0
            ? "Agent 를 고르면 그 조합으로 어떤 협업이 성립하는지 여기에 나타납니다."
            : "협업은 능력 어휘로 기술된 정의에서 파생됩니다. 다른 Agent 조합이면 다른 협업이 성립합니다."}
        </p>
      </div>

      <div className="grid gap-4">
        {workflows.map((workflow) => {
          const roles = rolesOf(workflow, chosen);
          const missing = roles.filter((role) => role.mine === null);
          const diagnosed = cardOf.get(workflow.id) ?? null;
          const ready = missing.length === 0 && diagnosed !== null && diagnosed.card.actionable;

          return (
            <article
              key={workflow.id}
              aria-label={workflow.title}
              className="rounded-lg border border-neutral-200 bg-white p-5"
            >
              {/* 주인공은 "내가 고른 Agent 가 무슨 역할을 맡아 어떻게 넘기는가"다.
                  업무 제목을 먼저 두면 고정된 금융 업무 목록으로 읽힌다. */}
              <RoleChain roles={roles} />

              <p className="mt-4 border-t border-neutral-200 pt-3 text-xs text-neutral-500">
                이 조합이 수행하는 업무 · {workflow.title}
              </p>

              {diagnosed === null || !diagnosed.card.actionable ? (
                <p className="mt-3 text-xs text-neutral-500">
                  지금 이 계좌에서는 해당하는 건이 없습니다.
                </p>
              ) : (
                <div className="mt-3">
                  {/* jsdom 에서 details 안은 보이지 않는 것으로 판정된다 — 근거는 늘 펼쳐 둔다 */}
                  <p className="text-xs text-neutral-500">지금 이 업무가 성립하는 근거</p>
                  <div className="mt-2">
                    <DiagnosisCard card={diagnosed.card} work={diagnosed.work} />
                  </div>
                </div>
              )}

              {ready && (
                <button
                  type="button"
                  onClick={() => onPreview(workflow.id)}
                  className="mt-4 rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700"
                >
                  협업 미리보기
                </button>
              )}
            </article>
          );
        })}
      </div>
    </section>
  );
}
