"use client";

import { useState } from "react";
import type { FormEvent, ReactElement } from "react";

import { ApiError, apiBase, getNetwork, registerAgent } from "@/lib/api";
import { readString } from "@/lib/detail";
import { eventLabel } from "@/lib/event-labels";
import type { AuditEvent, Network, RegisteredAgent } from "@/types/api";

type Props = {
  sessionId: string;
  agents: RegisteredAgent[];
  events: AuditEvent[];
  onRegistered: () => void;
};

// 등록 시도는 최근 것만 짧게 — 전체 이력은 사용자 보드의 활동 패널이 갖는다
const HISTORY_LIMIT = 5;

// 인증 기관 목록(server registry.ALLOWED_AGENT_PATHS)에 등재됐지만 seed 등록에서 빠진 둘이다.
// 등록해야 채워지는 자리가 있다는 것을 심사자가 알 방법이 없어서 여기서 내놓는다.
// card-c 가 먼저다 — 대표 흐름인 상담에서 등록의 효과가 곧바로 드러나는 쪽이고, 제출한
// 기능명세서가 심사자에게 안내한 주소도 이것이다. credit-guard 를 먼저 등록하면 상담 결과는
// 그대로라 등록이 아무 일도 하지 않은 것처럼 보인다.
const CANDIDATES = [
  { id: "card-c", path: "/agents/card-c", effect: "카드 상담에 C은행이 더해집니다" },
  {
    id: "credit-guard",
    path: "/agents/credit-guard",
    effect: "보이스피싱 긴급 대응의 명의도용 차단 자리가 채워집니다",
  },
];

/** 방금 등록한 기관이 채운 자리를 서버 판정에서 읽는다 — 화면이 능력을 스스로 대조하지 않는다. */
async function joinedWorkflows(sessionId: string, agentId: string) {
  let network: Network;
  try {
    network = await getNetwork(sessionId);
  } catch {
    return [];
  }
  return network.workflows.flatMap((workflow) =>
    workflow.steps
      .filter((step) => step.agents.some((agent) => agent.id === agentId))
      .map((step) => ({
        workflow: workflow.title,
        capability: step.capability_name,
        executable: workflow.executable,
      })),
  );
}

export default function AgentRegistry({
  sessionId,
  agents,
  events,
  onRegistered,
}: Props): ReactElement {
  const [cardUrl, setCardUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);
  // 등록의 효과 — 이 기관이 어느 업무의 어느 자리를 채웠는가. 판정은 서버가 한다
  const [joined, setJoined] = useState<Array<{ workflow: string; capability: string; executable: boolean }>>([]);
  const [error, setError] = useState<{ code?: string; reason: string } | null>(null);
  const unregistered = CANDIDATES.filter(
    (candidate) => !agents.some((agent) => agent.id === candidate.id),
  );
  const registrationEvents = events
    .filter((event) => (
      event.type === "agent_registered" || event.type === "agent_registration_rejected"
    ))
    .sort((left, right) => right.occurred_at.localeCompare(left.occurred_at))
    .slice(0, HISTORY_LIMIT);

  async function submit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setSuccess(null);
    setError(null);
    setJoined([]);
    try {
      const result = await registerAgent(sessionId, cardUrl);
      if (!result.accepted) {
        setError({ code: result.reason_code, reason: result.reason });
        return;
      }
      setCardUrl("");
      setSuccess(`${result.agent.name} 등록 완료`);
      setJoined(await joinedWorkflows(sessionId, result.agent.id));
      onRegistered();
    } catch (caught) {
      setError({ reason: caught instanceof ApiError ? caught.reason : "에이전트를 등록하지 못했습니다" });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-8">
      <section className="rounded-lg border border-neutral-200 bg-white p-6">
        <h2 className="text-sm font-medium text-neutral-600">Agent Card 등록</h2>
        {unregistered.length > 0 && (
          <div className="mt-3 rounded-lg border border-neutral-200 bg-neutral-50 p-4">
            <p className="text-sm text-neutral-700">
              아직 등록되지 않은 인증 기관입니다. 눌러서 주소를 채우고 등록해 보세요.
            </p>
            <ul className="mt-3 space-y-3">
              {unregistered.map((candidate) => (
                <li key={candidate.id}>
                  <button
                    type="button"
                    onClick={() => setCardUrl(`${apiBase()}${candidate.path}`)}
                    className="font-mono text-xs text-blue-600 hover:text-blue-700"
                  >
                    {apiBase()}{candidate.path}
                  </button>
                  <p className="mt-1 text-xs text-neutral-600">{candidate.effect}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
        <form onSubmit={submit} className="mt-4 flex flex-col gap-3 sm:flex-row">
          <label className="flex-1 text-sm text-neutral-600">
            <span className="sr-only">Agent Card URL</span>
            <input
              type="text"
              value={cardUrl}
              onChange={(event) => setCardUrl(event.target.value)}
              placeholder="Agent Card URL"
              className="w-full rounded-lg border border-neutral-200 bg-neutral-50 px-4 py-3 text-neutral-700 placeholder:text-neutral-400"
            />
          </label>
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700 disabled:cursor-not-allowed disabled:bg-neutral-200 disabled:text-neutral-600"
          >
            Agent 등록
          </button>
        </form>
        {success && <div role="status" className="mt-4 space-y-2">
          <p className="text-sm text-green-600">{success}</p>
          {joined.length > 0 && <ul className="space-y-1">
            {joined.map((item) => <li key={`${item.workflow}-${item.capability}`} className="text-sm text-neutral-700">
              이제 <span className="text-neutral-900">{item.workflow}</span>의{" "}
              <span className="text-neutral-900">{item.capability}</span> 자리를 맡습니다
              {item.executable && <span className="ml-2 rounded-md border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-xs text-emerald-700">이 업무가 실행 가능해졌습니다</span>}
            </li>)}
          </ul>}
        </div>}
        {error && <div role="alert" className="mt-4 text-sm text-red-600">
          {error.code && <p className="font-mono">{error.code}</p>}
          <p className="mt-1">{error.reason}</p>
        </div>}
      </section>

      <section className="rounded-lg border border-neutral-200 bg-white p-6">
        <h2 className="text-sm font-medium text-neutral-600">등록된 Agent</h2>
        {agents.length === 0
          ? <p className="mt-4 text-sm text-neutral-500">등록된 Agent가 없습니다.</p>
          : <ul className="mt-4 divide-y divide-neutral-200">{agents.map((agent) => (
            <li key={agent.id} className="py-4 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-start gap-2">
                <div>
                  <p className="text-sm font-medium text-neutral-900">{agent.name}</p>
                  <p className="mt-1 text-sm text-neutral-600">{agent.institution}</p>
                </div>
                <span className="ml-auto rounded border border-neutral-300 px-2 py-1 text-xs text-neutral-700">
                  {agent.scope === "global" ? "기본 등록" : "이 세션에서 등록"}
                </span>
              </div>
              <p className="mt-3 font-mono text-xs text-neutral-500">{agent.id}</p>
              <ul className="mt-2 flex flex-wrap gap-2">{agent.skills.map((skill) => (
                <li key={skill.id} className="rounded border border-neutral-200 px-2 py-1 text-xs text-neutral-700">
                  {skill.name}
                </li>
              ))}</ul>
              <time dateTime={agent.registered_at} className="mt-3 block text-xs text-neutral-500">
                {new Date(agent.registered_at).toLocaleString("ko-KR")}
              </time>
            </li>
          ))}</ul>}
      </section>

      <section className="rounded-lg border border-neutral-200 bg-white p-6">
        <h2 className="text-sm font-medium text-neutral-600">최근 등록 시도</h2>
        {registrationEvents.length === 0
          ? <p className="mt-4 text-sm text-neutral-500">등록 시도 이력이 없습니다.</p>
          : <ol className="mt-4 space-y-3">{registrationEvents.map((event) => {
            const rejected = event.type === "agent_registration_rejected";
            const name = readString(event.detail, "name") ?? readString(event.detail, "agent_id");
            const reasonCode = readString(event.detail, "reason_code");
            const reason = readString(event.detail, "reason");
            return (
              <li key={event.id} className="border-l-2 border-neutral-300 pl-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className={rejected ? "text-red-600" : "text-green-600"}>
                    {eventLabel(event)}
                  </span>
                  <time dateTime={event.occurred_at} className="text-xs text-neutral-500">
                    {new Date(event.occurred_at).toLocaleString("ko-KR")}
                  </time>
                </div>
                {rejected ? <>
                  {reasonCode && <p className="mt-1 font-mono text-xs text-neutral-700">{reasonCode}</p>}
                  {reason && <p className="mt-1 text-neutral-600">{reason}</p>}
                </> : name && <p className="mt-1 text-neutral-700">{name}</p>}
              </li>
            );
          })}</ol>}
      </section>
    </div>
  );
}
