"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import type { Dispatch, SetStateAction } from "react";

import { ApiError, getDiagnosis, getInbox, getNetwork, getSession, listWorks, runDiagnosis } from "@/lib/api";
import { loadSelection, saveSelection } from "@/lib/agent-selection";
import { readString } from "@/lib/detail";
import { clearSessionId, saveSessionId } from "@/lib/session-storage";
import { useEvents } from "@/lib/useEvents";
import type { AuditEvent, ConsentCard as ConsentCardData, DiagnosisResponse, InboxItem, InputRequiredInboxItem, Network, SessionInfo, Work } from "@/types/api";

import { ActivityPanel } from "./ActivityPanel";
import AgentConversation from "./AgentConversation";
import AgentPicker from "./AgentPicker";
import AskBrain from "./AskBrain";
import CollaborationCatalog from "./CollaborationCatalog";
import CompletionSummary from "./CompletionSummary";
import ConsentCard from "./ConsentCard";
import Inbox from "./Inbox";
import InputRequestCard from "./InputRequestCard";
import MandateCard from "./MandateCard";
import MyAgentsPanel from "./MyAgentsPanel";
import PoliceReportForm from "./PoliceReportForm";
import ProfileSummary from "./ProfileSummary";
import Spinner from "./Spinner";

// 화면의 뼈대는 "내가 고른 Agent 로 협업을 만든다"의 진행이다. 업무 목록이 아니라 이 순서가
// 제품의 정의라서 단계를 화면에 드러낸다.
const STAGES = [
  { id: 1, label: "Agent 선택" },
  { id: 2, label: "가능한 협업" },
  { id: 3, label: "미리보기·승인" },
  { id: 4, label: "실행" },
  { id: 5, label: "결과·기록" },
] as const;

type LoadedWorkspace = {
  session: SessionInfo;
  network: Network;
  diagnosis: DiagnosisResponse;
  // 사용자가 미리보기로 넘어간 협업 — 동의·위임장은 이 협업 하나에 대해 진행된다
  selected: string | null;
  // 위임장 카드가 쓰는 범위다 — 고른 뒤에 열리는 카드는 동의 카드가 불러와 onLoaded 로 올려준다
  consentCard: ConsentCardData | null;
  inbox: InboxItem[];
  works: Work[];
};
type WorkspaceState = LoadedWorkspace & { sessionId: string; dispatchStarted?: boolean };

async function loadWorkspace(sessionId: string): Promise<LoadedWorkspace> {
  const session = await getSession(sessionId);
  saveSessionId(sessionId);

  let diagnosis: DiagnosisResponse;
  try {
    diagnosis = await getDiagnosis(sessionId);
  } catch (caught) {
    if (
      caught instanceof ApiError
      && caught.status === 404
      && caught.code === "diagnosis_not_found"
    ) {
      diagnosis = await runDiagnosis(sessionId);
    } else {
      throw caught;
    }
  }
  // 진행 중이던 협업은 서버가 남긴 동의 기록으로 되찾는다 — 고르기는 화면 상태라 사라진다
  const [network, inbox, works] = await Promise.all([
    getNetwork(sessionId),
    getInbox(sessionId),
    listWorks(sessionId),
  ]);
  return { session, network, diagnosis, selected: null, consentCard: null, inbox, works };
}

// 승인 단계는 서버가 정한다 — 화면은 Work·인박스를 다시 읽을 뿐 상태 문구를 만들지 않는다
function refreshWorkspace(sessionId: string, setLoaded: Dispatch<SetStateAction<WorkspaceState | null>>): Promise<void> {
  return Promise.all([listWorks(sessionId), getInbox(sessionId)])
    .then(([works, inbox]) => {
      setLoaded((current) => current?.sessionId === sessionId ? { ...current, works, inbox } : current);
    })
    .catch(() => undefined);
}

// 무엇에 동의했는지도 응답에만 있다 — 고르기는 화면 상태라 새로고침으로 사라진다
function activeConsentWorkflow(events: AuditEvent[]): string | null {
  let workflowId: string | null = null;
  for (const event of events) {
    if (event.type === "consent_granted") workflowId = readString(event.detail, "workflow_id");
    if (event.type === "consent_revoked") workflowId = null;
  }
  return workflowId;
}

// 만료 시각은 발급 응답에만 있다 — 새로고침 뒤에는 감사 이벤트에서 되찾되 철회 이후는 비운다
function activeMandateExpiry(events: AuditEvent[]): string | null {
  let expiresAt: string | null = null;
  for (const event of events) {
    if (event.type === "mandate_issued") expiresAt = readString(event.detail, "expires_at");
    if (event.type === "mandate_revoked") expiresAt = null;
  }
  return expiresAt;
}

function StageBar({ stage, furthest, onGo }: { stage: number; furthest: number; onGo: (stage: number) => void }) {
  return (
    <ol aria-label="진행 단계" className="flex flex-wrap gap-2 text-xs">
      {STAGES.map((item) => {
        const done = item.id < furthest;
        const current = item.id === stage;
        return (
          <li key={item.id}>
            <button
              type="button"
              disabled={item.id > furthest}
              aria-current={current ? "step" : undefined}
              onClick={() => onGo(item.id)}
              className={
                current
                  ? "rounded-md border border-blue-600 bg-blue-950 px-3 py-2 text-blue-200"
                  : done
                    ? "rounded-md border border-neutral-700 px-3 py-2 text-neutral-300 hover:border-neutral-500"
                    : "rounded-md border border-neutral-800 px-3 py-2 text-neutral-600"
              }
            >
              {item.id}. {item.label}
            </button>
          </li>
        );
      })}
    </ol>
  );
}

export default function SessionWorkspace({ sessionId }: { sessionId: string }) {
  const routerRef = useRef(useRouter());
  const requestRef = useRef<{ sessionId: string; promise: Promise<LoadedWorkspace> } | null>(null);
  const [loaded, setLoaded] = useState<WorkspaceState | null>(null);
  const [error, setError] = useState<{ sessionId: string; message: string } | null>(null);
  const [openPoliceWorkId, setOpenPoliceWorkId] = useState<string | null>(null);
  const [openInputWorkId, setOpenInputWorkId] = useState<string | null>(null);
  const [agents, setAgents] = useState<string[]>([]);
  // 앞 단계를 다시 보고 싶을 때만 쓴다 — 비어 있으면 진행 상태가 단계를 정한다
  const [viewStage, setViewStage] = useState<number | null>(null);
  const eventFeed = useEvents(sessionId);
  const latestWorkEventId = eventFeed.events.reduce(
    (latest, event) => event.type === "work_created" || event.type === "work_updated" ? Math.max(latest, event.id) : latest,
    0,
  );

  useEffect(() => {
    setAgents(loadSelection(sessionId));
    setViewStage(null);
  }, [sessionId]);

  useEffect(() => {
    let active = true;
    if (requestRef.current?.sessionId !== sessionId) {
      requestRef.current = { sessionId, promise: loadWorkspace(sessionId) };
    }
    requestRef.current.promise
      .then((result) => {
        if (active) setLoaded({ ...result, sessionId });
      })
      .catch((caught: unknown) => {
        if (!active) return;
        if (caught instanceof ApiError && caught.status === 404 && caught.code === "not_found") {
          clearSessionId();
          routerRef.current.push("/");
        } else {
          setError({
            sessionId,
            message: caught instanceof ApiError ? caught.reason : "세션을 불러오지 못했습니다",
          });
        }
      });
    return () => {
      active = false;
    };
  }, [sessionId]);

  useEffect(() => {
    if (!latestWorkEventId || loaded?.sessionId !== sessionId) return;
    void refreshWorkspace(sessionId, setLoaded);
  }, [latestWorkEventId, loaded?.sessionId, sessionId]);

  if (error?.sessionId === sessionId) {
    return <main className="mx-auto max-w-6xl px-6 py-10 text-sm text-red-400" role="alert">{error.message}</main>;
  }
  if (loaded?.sessionId !== sessionId) {
    return (
      <main className="mx-auto flex max-w-6xl items-center gap-3 px-6 py-10 text-sm text-neutral-400">
        <Spinner />
        세션과 진단 결과를 불러오는 중…
      </main>
    );
  }

  const delegationWorks = loaded.works.filter((item) => item.kind === "delegation");
  const dispatched = delegationWorks.length > 0 || loaded.dispatchStarted === true;
  const finished = delegationWorks.length > 0 && delegationWorks.every((item) => item.status !== "in_progress");
  const consentApproved = !loaded.inbox.some((item) => item.type === "consent");
  const hasMandate = consentApproved && !loaded.inbox.some((item) => item.type === "mandate");
  const refresh = () => { void refreshWorkspace(sessionId, setLoaded); };
  // 재개가 끝나면 서버 인박스에서 항목이 사라진다 — 카드는 그 사실을 따라 닫힌다
  const openInputRequest = loaded.inbox.find(
    (item): item is InputRequiredInboxItem => item.type === "input_required" && item.work_id === openInputWorkId,
  );
  const updateRemaining = (llmCallsRemaining: number) => setLoaded((current) => (
    current?.sessionId === sessionId
      ? { ...current, session: { ...current.session, llm_calls_remaining: llmCallsRemaining } }
      : current
  ));
  // 고른 것이 화면에서 사라져도 서버가 남긴 동의 기록이 진행 중이던 협업을 안다
  const selectedWorkflowId = loaded.selected ?? activeConsentWorkflow(eventFeed.events);
  const selectedCard = loaded.diagnosis.cards.find((item) => item.card.workflow_id === selectedWorkflowId);

  // 진행은 서버가 아는 것(동의·실행·완료)까지만 자동으로 앞선다. Agent 를 하나 골랐다고
  // 화면이 다음 단계로 튀면 나머지를 고를 수 없다 — ②로 넘어가는 것은 사용자가 정한다.
  const progressed = finished ? 5 : dispatched ? 4 : selectedWorkflowId !== null ? 3 : 1;
  const furthest = agents.length > 0 ? Math.max(progressed, 2) : progressed;
  // 인박스가 비어 있는 것만으로는 동의한 것이 아니다 — 아직 아무것도 시작하지 않았을 때도
  // 비어 있다. 협업을 고른 뒤에 동의 항목이 사라진 것이 승인의 증거다.
  const consentGranted = selectedWorkflowId !== null && consentApproved;
  // 동의한 뒤에는 Agent 구성이 서버에 확정돼 있다 — 앞 단계로 되돌려 보여주지 않는다
  const lowest = consentGranted ? 3 : 1;
  const stage = Math.min(Math.max(viewStage ?? progressed, lowest), furthest);

  const chooseAgents = (next: string[]) => {
    setAgents(next);
    saveSelection(sessionId, next);
  };
  const preview = (workflowId: string) => {
    setLoaded((current) => current?.sessionId === sessionId ? { ...current, selected: workflowId, consentCard: null } : current);
    setViewStage(null);
  };

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
      <header className="grid gap-5 border-b border-neutral-800 pb-6 lg:grid-cols-[1fr_auto]">
        <ProfileSummary profile={loaded.session.profile} />
        <p className="text-sm text-neutral-400">
          LLM 잔여 호출 <span className="font-semibold tabular-nums text-white">{loaded.session.llm_calls_remaining}</span>
        </p>
      </header>

      <StageBar stage={stage} furthest={furthest} onGo={setViewStage} />

      <Inbox items={loaded.inbox} onOpenPoliceReport={setOpenPoliceWorkId} onOpenInputRequest={setOpenInputWorkId} />
      {openPoliceWorkId && <PoliceReportForm
        sessionId={sessionId}
        workId={openPoliceWorkId}
        onSubmitted={refresh}
      />}
      {openInputRequest && <InputRequestCard
        sessionId={sessionId}
        item={openInputRequest}
        onResolved={refresh}
      />}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(18rem,1fr)]">
        <section aria-label="협업 진행" className="space-y-4">
          {stage === 1 && <>
            <AgentPicker agents={loaded.network.agents} selected={agents} onChange={chooseAgents} />
            {agents.length > 0 && (
              <button
                type="button"
                onClick={() => setViewStage(2)}
                className="rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200"
              >
                가능한 협업 보기
              </button>
            )}
          </>}

          {stage === 2 && <>
            <CollaborationCatalog
              workflows={loaded.network.workflows}
              cards={loaded.diagnosis.cards}
              selected={agents}
              onPreview={preview}
            />
            <button
              type="button"
              onClick={() => setViewStage(1)}
              className="rounded-lg border border-neutral-700 px-4 py-3 text-sm text-neutral-300 hover:border-neutral-500"
            >
              Agent 더 고르기
            </button>
          </>}

          {stage >= 3 && selectedCard && <>
            <div id="consent-card" tabIndex={-1}><ConsentCard
              sessionId={sessionId}
              workflowId={selectedCard.card.workflow_id}
              approved={consentApproved}
              initialCard={loaded.consentCard ?? undefined}
              onLoaded={(card) => setLoaded((current) => current?.sessionId === sessionId ? { ...current, consentCard: card } : current)}
              onGranted={refresh}
              onRevoked={refresh}
            /></div>
            {loaded.consentCard && consentApproved && <div id="mandate-card" tabIndex={-1}><MandateCard
              sessionId={sessionId}
              steps={loaded.consentCard.scope.steps}
              hasMandate={hasMandate}
              dispatched={dispatched}
              finished={finished}
              expiresAt={activeMandateExpiry(eventFeed.events)}
              onDispatched={() => {
                setLoaded((current) => current?.sessionId === sessionId ? { ...current, dispatchStarted: true } : current);
                refresh();
              }}
              onRevoked={refresh}
            /></div>}
          </>}

          {stage >= 4 && dispatched && <AgentConversation events={eventFeed.events} />}
          {stage >= 5 && finished && <>
            <CompletionSummary works={loaded.works} />
            <AskBrain
              sessionId={sessionId}
              remaining={loaded.session.llm_calls_remaining}
              onRemainingChange={updateRemaining}
            />
          </>}
        </section>

        <aside className="space-y-4">
          <MyAgentsPanel
            agents={loaded.network.agents}
            selected={agents}
            locked={consentGranted}
            onRemove={(agentId) => chooseAgents(agents.filter((id) => id !== agentId))}
          />
          <ActivityPanel sessionId={sessionId} events={eventFeed.events} connected={eventFeed.connected} />
        </aside>
      </div>
    </main>
  );
}
