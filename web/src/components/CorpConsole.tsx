"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import type { ReactElement } from "react";

import { ApiError, getSession, listAgents, listRequests } from "@/lib/api";
import { clearSessionId, loadSessionId } from "@/lib/session-storage";
import { useEvents } from "@/lib/useEvents";
import type { AuditEvent, CompanyRequest, RegisteredAgent } from "@/types/api";

import AgentRegistry from "./AgentRegistry";
import RequestInbox from "./RequestInbox";

type TabId = "registry" | "requests" | "stats";

interface TabPlaceholderProps {
  sessionId: string;
  selectedAgentId: string | null;
  events: AuditEvent[];
  connected: boolean;
  refreshAgents: () => Promise<void>;
}

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "registry", label: "에이전트 등록" },
  { id: "requests", label: "요청함" },
  { id: "stats", label: "현황" },
];

function SessionGuide(): ReactElement {
  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <section className="max-w-2xl rounded-lg border border-neutral-800 bg-[#141414] p-6">
        <h1 className="text-lg font-semibold text-white">데모 세션을 먼저 시작해 주세요</h1>
        <p className="mt-2 text-sm leading-relaxed text-neutral-400">
          기업 콘솔은 사용자 데모와 같은 세션의 등록 기관과 요청을 보여줍니다.
        </p>
        <Link href="/" className="mt-5 inline-block rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200">
          데모 세션 시작하기
        </Link>
      </section>
    </main>
  );
}

function TabPlaceholder(props: TabPlaceholderProps): ReactElement {
  void props;
  return (
    <section className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
      <p className="text-sm text-neutral-400">다음 단계에서 연결됩니다.</p>
    </section>
  );
}

function ActiveConsole({ sessionId }: { sessionId: string }): ReactElement {
  const [agents, setAgents] = useState<RegisteredAgent[]>([]);
  const [selectedAgentId, setSelectedAgentId] = useState<string | null>(null);
  const [selectedTab, setSelectedTab] = useState<TabId>("registry");
  const [requests, setRequests] = useState<CompanyRequest[]>([]);
  const [error, setError] = useState<string | null>(null);
  const { events, connected } = useEvents(sessionId);

  const refreshAgents = useCallback(async () => {
    try {
      const nextAgents = await listAgents(sessionId);
      setAgents(nextAgents);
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

  const requestEventId = useMemo(() => {
    const requestWorkIds = new Set(requests.map((request) => request.work_id));
    return events.reduce((latest, event) => {
      const delegationEvent = ["delegation_started", "delegation_succeeded", "delegation_failed"].includes(event.type)
        && event.detail.agent_id === selectedAgentId;
      const workEvent = event.type === "work_updated" && event.work_id !== null && requestWorkIds.has(event.work_id);
      return delegationEvent || workEvent ? Math.max(latest, event.id) : latest;
    }, 0);
  }, [events, requests, selectedAgentId]);

  useEffect(() => {
    void refreshRequests();
  }, [refreshRequests, requestEventId]);

  function selectTab(tab: TabId): void {
    setSelectedTab(tab);
  }

  const tabProps: TabPlaceholderProps = {
    sessionId,
    selectedAgentId,
    events,
    connected,
    refreshAgents,
  };

  return (
    <main className="mx-auto max-w-6xl space-y-8 px-6 py-10">
      <header className="flex flex-wrap items-center gap-4 border-b border-neutral-800 pb-6">
        <h1 className="text-2xl font-semibold text-white">기업 콘솔</h1>
        <label className="ml-auto flex items-center gap-2 text-sm text-neutral-400">
          기관
          <select
            aria-label="기관 선택"
            value={selectedAgentId ?? ""}
            disabled={agents.length === 0}
            onChange={(event) => setSelectedAgentId(event.target.value || null)}
            className="rounded-lg border border-neutral-800 bg-neutral-900 px-4 py-3 text-neutral-300 disabled:text-neutral-500"
          >
            {agents.length === 0 && <option value="">등록된 기관 없음</option>}
            {agents.map((agent) => <option key={agent.id} value={agent.id}>{agent.name}</option>)}
          </select>
        </label>
        <Link href={`/session/${sessionId}`} className="text-sm text-blue-400 hover:text-blue-300">
          사용자 모드로 돌아가기 →
        </Link>
      </header>

      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}

      <div role="tablist" aria-label="기업 콘솔 메뉴" className="flex gap-2 border-b border-neutral-800">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={selectedTab === tab.id}
            disabled={tab.id !== "registry" && selectedAgentId === null}
            onClick={() => selectTab(tab.id)}
            className={`border-b-2 px-3 py-3 text-sm disabled:cursor-not-allowed disabled:text-neutral-600 ${selectedTab === tab.id ? "border-blue-500 text-white" : "border-transparent text-neutral-500 hover:text-neutral-300"}`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {selectedTab === "registry"
        ? <AgentRegistry sessionId={sessionId} agents={agents} events={events} onRegistered={refreshAgents} />
        : selectedTab === "requests"
          ? selectedAgentId
            ? <RequestInbox sessionId={sessionId} agentId={selectedAgentId} requests={requests} events={events} onAcknowledged={() => void refreshRequests()} />
            : <section className="rounded-lg border border-neutral-800 bg-[#141414] p-6"><p className="text-sm text-neutral-500">요청함을 볼 등록 기관이 없습니다.</p></section>
          : <TabPlaceholder {...tabProps} />}
    </main>
  );
}

export default function CorpConsole(): ReactElement {
  const [sessionId, setSessionId] = useState<string | null>(() => loadSessionId());
  const [validatedSessionId, setValidatedSessionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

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

  if (!sessionId) return <SessionGuide />;
  if (error) return <main className="mx-auto max-w-6xl px-6 py-10 text-sm text-red-400" role="alert">{error}</main>;
  if (validatedSessionId !== sessionId) {
    return <main className="mx-auto max-w-6xl px-6 py-10 text-sm text-neutral-400">기업 콘솔을 불러오는 중…</main>;
  }
  return <ActiveConsole sessionId={sessionId} />;
}
