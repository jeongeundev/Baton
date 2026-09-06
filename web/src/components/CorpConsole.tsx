"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactElement } from "react";

import { ApiError, getNetwork, getSession, listAgents, listRequests, startSession } from "@/lib/api";
import { latestRelatedEventId } from "@/lib/corp-events";
import { clearSessionId, loadSessionId, saveSessionId } from "@/lib/session-storage";
import { useEvents } from "@/lib/useEvents";
import type { CompanyRequest, Network, RegisteredAgent } from "@/types/api";
import type { CorpTabId } from "@/types/corp";

import AgentRegistry from "./AgentRegistry";
import CorpStats from "./CorpStats";
import CorpWorkflow from "./CorpWorkflow";
import NetworkOverview from "./NetworkOverview";
import NetworkWorkflows from "./NetworkWorkflows";
import RequestInbox from "./RequestInbox";
import Spinner from "./Spinner";

const TABS: Array<{ id: CorpTabId; label: string }> = [
  { id: "registry", label: "Agent 등록" },
  { id: "requests", label: "요청함" },
  { id: "stats", label: "현황" },
];

function EmptyTab({ message }: { message: string }): ReactElement {
  return (
    <section className="rounded-lg border border-neutral-200 bg-white p-6">
      <p className="text-sm text-neutral-500">{message}</p>
    </section>
  );
}

type GuideProps = { onStart: () => void; busy: boolean; error: string | null };

// 기관은 마이데이터에 동의할 일이 없다 — 여기서 바로 콘솔을 연다. 다만 이 데모는 등록의
// 효과를 사용자 화면에서 확인할 수 있어야 하므로 양쪽이 세션 하나를 공유한다.
// 콘솔을 열기 전에도 네트워크는 읽을 수 있다 — 기관이 가장 먼저 볼 것은 "우리가 채울
// 자리가 있는가"이므로 등록 현황과 빈 능력을 이 화면에서 먼저 내놓는다.
function SessionGuide({ onStart, busy, error }: GuideProps): ReactElement {
  const [network, setNetwork] = useState<Network | null>(null);
  const [networkError, setNetworkError] = useState<string | null>(null);

  useEffect(() => {
    getNetwork(null)
      .then(setNetwork)
      .catch((caught: unknown) => {
        setNetworkError(
          caught instanceof ApiError ? caught.reason : "네트워크를 불러오지 못했습니다",
        );
      });
  }, []);

  return (
    <main className="mx-auto max-w-6xl space-y-10 px-6 py-10">
      <section className="max-w-2xl rounded-lg border border-neutral-200 bg-white p-6">
        <h1 className="text-lg font-semibold text-neutral-900">기관 콘솔</h1>
        <p className="mt-2 text-sm leading-relaxed text-neutral-600">
          아래는 지금 네트워크에 등록된 Agent 와 아직 아무도 맡지 않은 능력입니다. 콘솔을 열면
          우리 기관 Agent 를 등록하고 위임된 요청을 처리합니다. 이 데모는 기관과 사용자가 세션
          하나를 공유해서, 등록의 효과를 사용자 화면에서 바로 확인할 수 있습니다.
        </p>
        {error && <p role="alert" className="mt-4 text-sm text-red-600">{error}</p>}
        <button
          type="button"
          onClick={onStart}
          disabled={busy}
          className="mt-5 rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700 disabled:cursor-not-allowed disabled:bg-neutral-200 disabled:text-neutral-600"
        >
          {busy ? "여는 중…" : "콘솔 열기"}
        </button>
      </section>

      {networkError !== null ? (
        <p role="alert" className="text-sm text-red-600">{networkError}</p>
      ) : network === null ? (
        <div className="flex items-center gap-3 text-sm text-neutral-600">
          <Spinner />
          네트워크를 불러오는 중…
        </div>
      ) : (
        <NetworkOverview network={network} />
      )}
    </main>
  );
}

function ActiveConsole({ sessionId }: { sessionId: string }): ReactElement {
  const [agents, setAgents] = useState<RegisteredAgent[]>([]);
  // 등록의 결과 — 우리 Agent 가 맡은 자리와 실행 가능해진 업무. 등록 직후 안내는 탭을
  // 옮기면 사라지므로 현황 탭이 같은 사실을 언제든 다시 보여준다.
  const [network, setNetwork] = useState<Network | null>(null);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [selectedTab, setSelectedTab] = useState<CorpTabId>("registry");
  const [requests, setRequests] = useState<CompanyRequest[]>([]);
  const [error, setError] = useState<string | null>(null);
  const { events, connected } = useEvents(sessionId);

  const refreshAgents = useCallback(async () => {
    try {
      const [nextAgents, nextNetwork] = await Promise.all([
        listAgents(sessionId),
        getNetwork(sessionId),
      ]);
      setAgents(nextAgents);
      setNetwork(nextNetwork);
      setSelectedAgentId((current) => (
        current && nextAgents.some((agent) => agent.id === current)
          ? current
          : nextAgents[0]?.id ?? null
      ));
      setError(null);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "기관 목록을 불러오지 못했습니다");
    }
  }, [sessionId]);

  useEffect(() => {
    void refreshAgents();
  }, [refreshAgents]);

  const refreshRequests = useCallback(async () => {
    if (!selectedAgentId) {
      setRequests([]);
      return;
    }
    try {
      setRequests(await listRequests(sessionId, selectedAgentId));
      setError(null);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "요청 목록을 불러오지 못했습니다");
    }
  }, [selectedAgentId, sessionId]);

  const requestEventId = useMemo(
    () => latestRelatedEventId(events, selectedAgentId, requests),
    [events, requests, selectedAgentId],
  );

  useEffect(() => {
    void refreshRequests();
  }, [refreshRequests, requestEventId]);

  function selectTab(tab: CorpTabId): void {
    setSelectedTab(tab);
  }

  return (
    <main className="mx-auto max-w-6xl space-y-8 px-6 py-10">
      <header className="flex flex-wrap items-center gap-4 border-b border-neutral-200 pb-6">
        <h1 className="text-2xl font-semibold text-neutral-900">기관 콘솔</h1>
        {!connected && <span className="text-xs text-neutral-500">연결 끊김 — 재연결 중</span>}
        <label className="ml-auto flex items-center gap-2 text-sm text-neutral-600">
          기관
          <select
            aria-label="기관 선택"
            value={selectedAgentId ?? ""}
            disabled={agents.length === 0}
            onChange={(event) => setSelectedAgentId(event.target.value || null)}
            className="rounded-lg border border-neutral-200 bg-neutral-50 px-4 py-3 text-neutral-700 disabled:text-neutral-500"
          >
            {agents.length === 0 && <option value="">등록된 기관 없음</option>}
            {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
          </select>
        </label>
        <Link href={`/session/${sessionId}`} className="text-sm text-blue-600 hover:text-blue-700">
          내 Workspace 로 →
        </Link>
      </header>

      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}

      <CorpWorkflow agents={agents} requests={requests} onOpenTab={selectTab} />

      <div role="tablist" aria-label="기관 콘솔 메뉴" className="flex gap-2 border-b border-neutral-200">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={selectedTab === tab.id}
            disabled={tab.id !== "registry" && selectedAgentId === null}
            onClick={() => selectTab(tab.id)}
            className={`border-b-2 px-3 py-3 text-sm disabled:cursor-not-allowed disabled:text-neutral-400 ${selectedTab === tab.id ? "border-blue-500 text-neutral-900" : "border-transparent text-neutral-500 hover:text-neutral-700"}`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {selectedTab === "registry" && (
        <AgentRegistry sessionId={sessionId} agents={agents} events={events} onRegistered={refreshAgents} />
      )}
      {selectedTab === "requests" && (selectedAgentId
        ? <RequestInbox sessionId={sessionId} agentId={selectedAgentId} requests={requests} events={events} onAcknowledged={() => void refreshRequests()} />
        : <EmptyTab message="요청함을 볼 등록 기관이 없습니다." />)}
      {selectedTab === "stats" && (selectedAgentId
        ? <div className="space-y-8">
          <CorpStats sessionId={sessionId} agentId={selectedAgentId} requests={requests} events={events} />
          {network && <NetworkWorkflows
            workflows={network.workflows}
            title="네트워크 협업 현황 — 우리 Agent 가 맡은 자리"
          />}
        </div>
        : <EmptyTab message="현황을 볼 등록 기관이 없습니다." />)}
    </main>
  );
}

export default function CorpConsole(): ReactElement {
  const [sessionId, setSessionId] = useState<string | null>(() => loadSessionId());
  const [validatedSessionId, setValidatedSessionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);

  async function openConsole(): Promise<void> {
    setStarting(true);
    setError(null);
    try {
      const started = await startSession();
      saveSessionId(started.session_id);
      setSessionId(started.session_id);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "콘솔을 열지 못했습니다");
    } finally {
      setStarting(false);
    }
  }

  useEffect(() => {
    if (!sessionId) return;
    let active = true;
    void getSession(sessionId)
      .then(() => {
        if (active) setValidatedSessionId(sessionId);
      })
      .catch((caught: unknown) => {
        if (!active) return;
        if (caught instanceof ApiError && caught.status === 404) {
          clearSessionId();
          setSessionId(null);
          return;
        }
        setError(caught instanceof ApiError ? caught.reason : "세션을 불러오지 못했습니다");
      });
    return () => {
      active = false;
    };
  }, [sessionId]);

  if (!sessionId) return <SessionGuide onStart={() => void openConsole()} busy={starting} error={error} />;
  if (error) return <main className="mx-auto max-w-6xl px-6 py-10 text-sm text-red-600" role="alert">{error}</main>;
  if (validatedSessionId !== sessionId) {
    return <main className="mx-auto max-w-6xl px-6 py-10 text-sm text-neutral-600">기관 콘솔을 불러오는 중…</main>;
  }
  return <ActiveConsole sessionId={sessionId} />;
}
