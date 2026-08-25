import type { ReactElement } from "react";

import type { AuditEvent, CompanyRequest, RegisteredAgent } from "@/types/api";

type WorkflowTab = "registry" | "requests" | "stats";
type StepStatus = "완료" | "지금 할 일" | "대기";

type Step = {
  number: string;
  title: string;
  detail: string;
  status: StepStatus;
  tab?: WorkflowTab;
};

export default function CorpWorkflow({
  agents,
  requests,
  onOpenTab,
}: {
  agents: RegisteredAgent[];
  requests: CompanyRequest[];
  events: AuditEvent[];
  onOpenTab: (tab: WorkflowTab) => void;
}): ReactElement {
  const sessionAgents = agents.filter((agent) => agent.scope === "session");
  const remainingRequests = requests.filter((request) => (
    request.result_type === null && request.status !== "confirmed"
  ));
  const registrationComplete = sessionAgents.length > 0;
  const requestsArrived = requests.length > 0;
  const acknowledgementComplete = requestsArrived && remainingRequests.length === 0;
  const currentHumanStep = !registrationComplete
    ? "registry"
    : requestsArrived && !acknowledgementComplete
      ? "requests"
      : null;

  const steps: Step[] = [
    {
      number: "①",
      title: "에이전트 등록",
      detail: registrationComplete
        ? sessionAgents.map((agent) => agent.name).join(", ")
        : "기관 에이전트를 허브에 등록",
      status: registrationComplete ? "완료" : currentHumanStep === "registry" ? "지금 할 일" : "대기",
      tab: "registry",
    },
    {
      number: "②",
      title: "요청 도착",
      detail: requestsArrived ? `${requests.length}건 도착` : "사용자 위임 후 자동 도착",
      status: requestsArrived ? "완료" : "대기",
    },
    {
      number: "③",
      title: "접수 확인",
      detail: `${remainingRequests.length}건 남음`,
      status: acknowledgementComplete ? "완료" : currentHumanStep === "requests" ? "지금 할 일" : "대기",
      tab: "requests",
    },
    {
      number: "④",
      title: "사용자 상태 환류",
      detail: acknowledgementComplete ? "사용자 Work 갱신" : "접수 확인 후 자동 갱신",
      status: acknowledgementComplete ? "완료" : "대기",
    },
  ];

  return (
    <section aria-labelledby="corp-workflow-title">
      <h2 id="corp-workflow-title" className="mb-3 text-sm font-medium text-neutral-400">기업 업무 흐름</h2>
      <ol className="grid gap-3 md:grid-cols-4">
        {steps.map((step) => {
          const content = <>
            <div className="flex items-start justify-between gap-2">
              <span className="text-sm font-medium text-white">{step.number} {step.title}</span>
              <span className={step.status === "완료" ? "text-xs text-green-400" : step.status === "지금 할 일" ? "text-xs text-blue-400" : "text-xs text-neutral-500"}>
                {step.status}
              </span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-neutral-400">{step.detail}</p>
          </>;
          const className = `w-full rounded-lg border bg-[#141414] p-6 text-left ${step.status === "지금 할 일" ? "border-blue-500" : "border-neutral-800"}`;
          return (
            <li key={step.number}>
              {step.tab
                ? <button type="button" className={`${className} hover:border-neutral-600`} onClick={() => onOpenTab(step.tab!)}>{content}</button>
                : <div className={className}>{content}</div>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
