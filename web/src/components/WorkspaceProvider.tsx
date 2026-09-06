"use client";

import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import type { Dispatch, ReactNode, SetStateAction } from "react";

import { ApiError, getDiagnosis, getInbox, getNetwork, getSession, listWorks, runDiagnosis } from "@/lib/api";
import { loadSelection, saveSelection } from "@/lib/agent-selection";
import { readString } from "@/lib/detail";
import { clearSessionId, saveSessionId } from "@/lib/session-storage";
import { useEvents } from "@/lib/useEvents";

import Spinner from "./Spinner";
import type { AuditEvent, ConsentCard as ConsentCardData, DiagnosisResponse, InboxItem, Network, SessionInfo, Work } from "@/types/api";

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

export type Workspace = {
  sessionId: string;
  state: WorkspaceState;
  events: AuditEvent[];
  connected: boolean;
  // 내가 고른 Agent — 협업 후보를 구성할 뿐이고 실행 범위는 동의가 정한다
  agents: string[];
  chooseAgents: (next: string[]) => void;
  // 서버가 아는 진행. 화면은 이 값으로만 다음 단계를 열어 준다
  selectedWorkflowId: string | null;
  consentApproved: boolean;
  consentGranted: boolean;
  hasMandate: boolean;
  dispatched: boolean;
  finished: boolean;
  mandateExpiry: string | null;
  refresh: () => void;
  preview: (workflowId: string) => void;
  setConsentCard: (card: ConsentCardData) => void;
  markDispatched: () => void;
  updateRemaining: (llmCallsRemaining: number) => void;
};

const WorkspaceContext = createContext<Workspace | null>(null);

export function useWorkspace(): Workspace {
  const workspace = useContext(WorkspaceContext);
  if (workspace === null) throw new Error("Workspace 화면 밖에서 쓸 수 없습니다");
  return workspace;
}

type Props = { sessionId: string; children: ReactNode };

// 단계마다 화면이 갈리지만 세션·진단·네트워크는 한 번만 읽는다 — layout 이 이 Provider 를
// 들고 있으므로 단계를 옮겨도 다시 읽지 않는다.
export default function WorkspaceProvider({ sessionId, children }: Props) {
  const routerRef = useRef(useRouter());
  const requestRef = useRef<{ sessionId: string; promise: Promise<LoadedWorkspace> } | null>(null);
  const [loaded, setLoaded] = useState<WorkspaceState | null>(null);
  const [error, setError] = useState<{ sessionId: string; message: string } | null>(null);
  const [agents, setAgents] = useState<string[]>([]);
  const eventFeed = useEvents(sessionId);
  const latestWorkEventId = eventFeed.events.reduce(
    (latest, event) => event.type === "work_created" || event.type === "work_updated" ? Math.max(latest, event.id) : latest,
    0,
  );

  useEffect(() => setAgents(loadSelection(sessionId)), [sessionId]);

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
    return <main className="mx-auto max-w-6xl px-6 py-10 text-sm text-red-600" role="alert">{error.message}</main>;
  }
  if (loaded?.sessionId !== sessionId) {
    return (
      <main className="mx-auto flex max-w-6xl items-center gap-3 px-6 py-10 text-sm text-neutral-600">
        <Spinner />
        세션과 진단 결과를 불러오는 중…
      </main>
    );
  }

  const delegationWorks = loaded.works.filter((item) => item.kind === "delegation");
  const dispatched = delegationWorks.length > 0 || loaded.dispatchStarted === true;
  const finished = delegationWorks.length > 0 && delegationWorks.every((item) => item.status !== "in_progress");
  const consentApproved = !loaded.inbox.some((item) => item.type === "consent");
  // 고른 것이 화면에서 사라져도 서버가 남긴 동의 기록이 진행 중이던 협업을 안다
  const selectedWorkflowId = loaded.selected ?? activeConsentWorkflow(eventFeed.events);

  const workspace: Workspace = {
    sessionId,
    state: loaded,
    events: eventFeed.events,
    connected: eventFeed.connected,
    agents,
    chooseAgents: (next) => {
      setAgents(next);
      saveSelection(sessionId, next);
    },
    selectedWorkflowId,
    consentApproved,
    // 인박스가 비어 있는 것만으로는 동의한 것이 아니다 — 아직 아무것도 시작하지 않았을 때도
    // 비어 있다. 협업을 고른 뒤에 동의 항목이 사라진 것이 승인의 증거다.
    consentGranted: selectedWorkflowId !== null && consentApproved,
    hasMandate: consentApproved && !loaded.inbox.some((item) => item.type === "mandate"),
    dispatched,
    finished,
    mandateExpiry: activeMandateExpiry(eventFeed.events),
    refresh: () => { void refreshWorkspace(sessionId, setLoaded); },
    preview: (workflowId) => setLoaded((current) => (
      current?.sessionId === sessionId ? { ...current, selected: workflowId, consentCard: null } : current
    )),
    setConsentCard: (card) => setLoaded((current) => (
      current?.sessionId === sessionId ? { ...current, consentCard: card } : current
    )),
    markDispatched: () => setLoaded((current) => (
      current?.sessionId === sessionId ? { ...current, dispatchStarted: true } : current
    )),
    updateRemaining: (llmCallsRemaining) => setLoaded((current) => (
      current?.sessionId === sessionId
        ? { ...current, session: { ...current.session, llm_calls_remaining: llmCallsRemaining } }
        : current
    )),
  };

  return <WorkspaceContext.Provider value={workspace}>{children}</WorkspaceContext.Provider>;
}
