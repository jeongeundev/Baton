import type { ReactElement } from "react";

import { needsAcknowledgement } from "@/lib/corp-requests";
import type { CompanyRequest, RegisteredAgent } from "@/types/api";
import type { CorpTabId } from "@/types/corp";

type StepStatus = "완료" | "지금 할 일" | "대기";

type Step = {
  number: string;
  title: string;
  detail: string;
  status: StepStatus;
  tab?: CorpTabId;
};

export default function CorpWorkflow({
  agents,
  requests,
  onOpenTab,
}: {
  agents: RegisteredAgent[];
  requests: CompanyRequest[];
  onOpenTab: (tab: CorpTabId) => void;
}): ReactElement {
  const sessionAgents = agents.filter((agent) => agent.scope === "session");
  const remainingRequests = requests.filter(needsAcknowledgement);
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
      title: "Agent 등록",
      detail: registrationComplete
        ? sessionAgents.map((agent) => agent.name).join(", ")
        : "우리 기관 Agent 를 허브에 등록",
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
      detail: requestsArrived ? `${remainingRequests.length}건 남음` : "도착한 요청 없음",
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
      <h2 id="corp-workflow-title" className="mb-3 text-sm font-medium text-neutral-600">기관 업무 흐름</h2>
      <ol className="grid gap-3 md:grid-cols-4">
        {steps.map(({ tab, ...step }) => {
          const content = <>
            <div className="flex items-start justify-between gap-2">
              <span className="text-sm font-medium text-neutral-900">{step.number} {step.title}</span>
              <span className={step.status === "완료" ? "text-xs text-green-600" : step.status === "지금 할 일" ? "text-xs text-blue-600" : "text-xs text-neutral-500"}>
                {step.status}
              </span>
            </div>
            <p className="mt-2 text-xs leading-relaxed text-neutral-600">{step.detail}</p>
          </>;
          const className = `w-full rounded-lg border bg-white p-6 text-left ${step.status === "지금 할 일" ? "border-blue-500" : "border-neutral-200"}`;
          return (
            <li key={step.number}>
              {tab
                ? <button type="button" className={`${className} hover:border-neutral-400`} onClick={() => onOpenTab(tab)}>{content}</button>
                : <div className={className}>{content}</div>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
