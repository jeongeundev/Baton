"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ApiError, getConsentCard, getDiagnosis, getInbox, getSession, listWorks, runDiagnosis } from "@/lib/api";
import { clearSessionId, saveSessionId } from "@/lib/session-storage";
import { useEvents } from "@/lib/useEvents";
import type { ConsentCard as ConsentCardData, DiagnosisResponse, InboxItem, SessionInfo, Work } from "@/types/api";

import DiagnosisCard from "./DiagnosisCard";
import { ActivityPanel } from "./ActivityPanel";
import AskBrain from "./AskBrain";
import CompletionSummary from "./CompletionSummary";
import ConsentCard from "./ConsentCard";
import MandateCard from "./MandateCard";
import Inbox from "./Inbox";
import PoliceReportForm from "./PoliceReportForm";
import ProfileSummary from "./ProfileSummary";
import ResponsePlan from "./ResponsePlan";
import WorkBoard from "./WorkBoard";

type LoadedWorkspace = {
  session: SessionInfo;
  diagnosis: DiagnosisResponse;
  consentCard: ConsentCardData;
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
  const [consentCard, inbox, works] = await Promise.all([
    getConsentCard(sessionId),
    getInbox(sessionId),
    listWorks(sessionId),
  ]);
  return { session, diagnosis, consentCard, inbox, works };
}

export default function SessionWorkspace({ sessionId }: { sessionId: string }) {
  const routerRef = useRef(useRouter());
  const requestRef = useRef<{ sessionId: string; promise: Promise<LoadedWorkspace> } | null>(null);
  const [loaded, setLoaded] = useState<WorkspaceState | null>(null);
  const [error, setError] = useState<{ sessionId: string; message: string } | null>(null);
  const [openPoliceWorkId, setOpenPoliceWorkId] = useState<string | null>(null);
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
    let active = true;
    Promise.all([listWorks(sessionId), getInbox(sessionId)])
      .then(([works, inbox]) => {
        if (active) setLoaded((current) => current?.sessionId === sessionId ? { ...current, works, inbox } : current);
      })
      .catch(() => undefined);
    return () => { active = false; };
  }, [latestWorkEventId, loaded?.sessionId, sessionId]);

  if (error?.sessionId === sessionId) {
    return <main className="mx-auto max-w-6xl px-6 py-10 text-sm text-red-400" role="alert">{error.message}</main>;
  }
  if (loaded?.sessionId !== sessionId) {
    return (
      <main className="mx-auto flex max-w-6xl items-center gap-3 px-6 py-10 text-sm text-neutral-400">
        <span aria-hidden="true" className="size-4 animate-spin rounded-full border-2 border-neutral-700 border-t-blue-500" />
        세션과 진단 결과를 불러오는 중…
      </main>
    );
  }

  const delegationWorks = loaded.works.filter((item) => item.kind === "delegation");
  const dispatched = delegationWorks.length > 0 || loaded.dispatchStarted === true;
  const finished = delegationWorks.length > 0 && delegationWorks.every((item) => item.status !== "in_progress");
  const awaitingConsent = loaded.inbox.some((item) => item.type === "consent");
  const consentApproved = !awaitingConsent;
  const updateRemaining = (llmCallsRemaining: number) => setLoaded((current) => (
    current?.sessionId === sessionId
      ? { ...current, session: { ...current.session, llm_calls_remaining: llmCallsRemaining } }
      : current
  ));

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
      <Inbox items={loaded.inbox} onOpenPoliceReport={setOpenPoliceWorkId} />
      {openPoliceWorkId && <PoliceReportForm
        sessionId={sessionId}
        workId={openPoliceWorkId}
        onSubmitted={async () => {
          const [works, inbox] = await Promise.all([listWorks(sessionId), getInbox(sessionId)]);
          setLoaded((current) => current?.sessionId === sessionId ? { ...current, works, inbox } : current);
        }}
      />}
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(18rem,1fr)]">
        <section aria-label="대응 스트림" className="space-y-4">
          <DiagnosisCard diagnosis={loaded.diagnosis} />
          {loaded.diagnosis.work && <div id="consent-card" tabIndex={-1}><ConsentCard
            sessionId={sessionId}
            approved={consentApproved}
            initialCard={loaded.consentCard}
            onGranted={() => setLoaded((current) => current && current.sessionId === sessionId ? {
              ...current,
              inbox: current.inbox.filter((item) => item.type !== "consent").concat({ type: "mandate", title: "기관 신청 제출 위임장 승인" }),
            } : current)}
            onRevoked={() => setLoaded((current) => current && current.sessionId === sessionId ? {
              ...current,
              inbox: current.inbox.filter((item) => item.type !== "mandate").concat({ type: "consent", title: "긴급 대응 착수 동의" }),
            } : current)}
          /></div>}
          {loaded.diagnosis.work && consentApproved && <div id="mandate-card" tabIndex={-1}><MandateCard
            sessionId={sessionId}
            grants={loaded.consentCard.scope.grants}
            dispatched={dispatched}
            finished={finished}
            onDispatched={() => setLoaded((current) => current && current.sessionId === sessionId ? {
              ...current,
              inbox: current.inbox.filter((item) => item.type !== "mandate"),
              dispatchStarted: true,
            } : current)}
          /></div>}
          {finished && <>
            <CompletionSummary works={loaded.works} />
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
          </>}
        </section>
        <ActivityPanel sessionId={sessionId} eventFeed={eventFeed} />
      </div>
      <WorkBoard works={loaded.works} />
    </main>
  );
}
