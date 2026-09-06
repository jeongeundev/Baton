"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import type { Dispatch, SetStateAction } from "react";

import { ApiError, getConsentCard, getDiagnosis, getInbox, getSession, listWorks, runDiagnosis } from "@/lib/api";
import { readString } from "@/lib/detail";
import { clearSessionId, saveSessionId } from "@/lib/session-storage";
import { useEvents } from "@/lib/useEvents";
import type { AuditEvent, ConsentCard as ConsentCardData, DiagnosisResponse, InboxItem, InputRequiredInboxItem, SessionInfo, Work } from "@/types/api";

import DiagnosisCard from "./DiagnosisCard";
import { ActivityPanel } from "./ActivityPanel";
import AgentConversation from "./AgentConversation";
import AskBrain from "./AskBrain";
import CompletionSummary from "./CompletionSummary";
import ConsentCard from "./ConsentCard";
import MandateCard from "./MandateCard";
import Inbox from "./Inbox";
import InputRequestCard from "./InputRequestCard";
import PoliceReportForm from "./PoliceReportForm";
import ProfileSummary from "./ProfileSummary";
import ResponsePlan from "./ResponsePlan";
import Spinner from "./Spinner";
import WorkBoard from "./WorkBoard";

type LoadedWorkspace = {
  session: SessionInfo;
  diagnosis: DiagnosisResponse;
  // 사용자가 대응하기로 한 카드의 workflow — 동의·위임장은 이 업무 하나에 대해 진행된다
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
  // 카드가 한 장이면 고를 것이 없다 — 골든타임 시나리오에서 클릭을 하나 더 요구하지 않는다
  const only = diagnosis.cards.length === 1 ? diagnosis.cards[0] : null;
  const selected = only?.card.actionable ? only.card.workflow_id : null;
  const [consentCard, inbox, works] = await Promise.all([
    selected === null ? Promise.resolve(null) : getConsentCard(sessionId, selected),
    getInbox(sessionId),
    listWorks(sessionId),
  ]);
  return { session, diagnosis, selected, consentCard, inbox, works };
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

export default function SessionWorkspace({ sessionId }: { sessionId: string }) {
  const routerRef = useRef(useRouter());
  const requestRef = useRef<{ sessionId: string; promise: Promise<LoadedWorkspace> } | null>(null);
  const [loaded, setLoaded] = useState<WorkspaceState | null>(null);
  const [error, setError] = useState<{ sessionId: string; message: string } | null>(null);
  const [openPoliceWorkId, setOpenPoliceWorkId] = useState<string | null>(null);
  const [openInputWorkId, setOpenInputWorkId] = useState<string | null>(null);
  const eventFeed = useEvents(sessionId);
  const latestWorkEventId = eventFeed.events.reduce(
    (latest, event) => event.type === "work_created" || event.type === "work_updated" ? Math.max(latest, event.id) : latest,
    0,
  );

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
  // 고른 것이 화면에서 사라져도 서버가 남긴 동의 기록이 진행 중이던 업무를 안다
  const selectedWorkflowId = loaded.selected ?? activeConsentWorkflow(eventFeed.events);
  const selected = loaded.diagnosis.cards.find((item) => item.card.workflow_id === selectedWorkflowId);
  // 여러 업무가 동시에 성립했을 때만 고르게 한다 — 고르고 나면 그 업무의 승인 흐름만 남는다
  const choosing = selectedWorkflowId === null && loaded.diagnosis.cards.length > 1;
  const chooseWorkflow = (workflowId: string) => {
    setLoaded((current) => current?.sessionId === sessionId ? { ...current, selected: workflowId, consentCard: null } : current);
  };

  return (
    <main className="mx-auto max-w-6xl space-y-8 px-6 py-8">
      <header className="grid gap-5 border-b border-neutral-800 pb-6 lg:grid-cols-[1fr_auto]">
        <ProfileSummary profile={loaded.session.profile} />
        <div className="flex items-start gap-4 text-sm">
          <p className="text-neutral-400">
            LLM 잔여 호출 <span className="font-semibold tabular-nums text-white">{loaded.session.llm_calls_remaining}</span>
          </p>
          <Link href="/corp" className="text-blue-400 hover:text-blue-300">기업 콘솔 →</Link>
        </div>
      </header>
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
        <section aria-label="대응 스트림" className="space-y-4">
          {loaded.diagnosis.cards.length === 0 && <article className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
            <h2 className="text-sm font-medium text-neutral-400">지금 처리할 업무가 없습니다</h2>
            <p className="mt-1 text-sm leading-relaxed text-neutral-300">
              마이데이터 요약에서 대응이 필요한 신호를 찾지 못했습니다.
            </p>
          </article>}
          {loaded.diagnosis.cards.map((item) => <div key={item.card.workflow_id} className="space-y-2">
            <DiagnosisCard card={item.card} work={item.work} />
            {choosing && item.card.actionable && <button
              type="button"
              onClick={() => chooseWorkflow(item.card.workflow_id)}
              className="rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200"
            >{item.card.title} 대응 시작</button>}
          </div>)}
          {selected && <div id="consent-card" tabIndex={-1}><ConsentCard
            sessionId={sessionId}
            workflowId={selected.card.workflow_id}
            approved={consentApproved}
            initialCard={loaded.consentCard ?? undefined}
            onLoaded={(card) => setLoaded((current) => current?.sessionId === sessionId ? { ...current, consentCard: card } : current)}
            onGranted={refresh}
            onRevoked={refresh}
          /></div>}
          {selected && loaded.consentCard && consentApproved && <div id="mandate-card" tabIndex={-1}><MandateCard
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
          {dispatched && <AgentConversation events={eventFeed.events} />}
          {finished && <CompletionSummary works={loaded.works} />}
          <ResponsePlan
            sessionId={sessionId}
            remaining={loaded.session.llm_calls_remaining}
            onRemainingChange={updateRemaining}
          />
          <AskBrain
            sessionId={sessionId}
            remaining={loaded.session.llm_calls_remaining}
            onRemainingChange={updateRemaining}
          />
        </section>
        <ActivityPanel sessionId={sessionId} events={eventFeed.events} connected={eventFeed.connected} />
      </div>
      <WorkBoard works={loaded.works} />
    </main>
  );
}
