"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { ApiError, getDiagnosis, getSession, runDiagnosis } from "@/lib/api";
import { clearSessionId, saveSessionId } from "@/lib/session-storage";
import type { DiagnosisResponse, SessionInfo } from "@/types/api";

import DiagnosisCard from "./DiagnosisCard";
import ProfileSummary from "./ProfileSummary";

type LoadedWorkspace = { session: SessionInfo; diagnosis: DiagnosisResponse };
type WorkspaceState = LoadedWorkspace & { sessionId: string };

async function loadWorkspace(sessionId: string): Promise<LoadedWorkspace> {
  const session = await getSession(sessionId);
  saveSessionId(sessionId);

  try {
    return { session, diagnosis: await getDiagnosis(sessionId) };
  } catch (caught) {
    if (
      caught instanceof ApiError
      && caught.status === 404
      && caught.code === "diagnosis_not_found"
    ) {
      return { session, diagnosis: await runDiagnosis(sessionId) };
    }
    throw caught;
  }
}

export default function SessionWorkspace({ sessionId }: { sessionId: string }) {
  const routerRef = useRef(useRouter());
  const requestRef = useRef<{ sessionId: string; promise: Promise<LoadedWorkspace> } | null>(null);
  const [loaded, setLoaded] = useState<WorkspaceState | null>(null);
  const [error, setError] = useState<{ sessionId: string; message: string } | null>(null);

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
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(18rem,1fr)]">
        <section aria-label="대응 스트림">
          <DiagnosisCard diagnosis={loaded.diagnosis} />
        </section>
        <aside className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
          <h2 className="text-sm font-medium text-neutral-400">활동 패널</h2>
          <p className="mt-3 text-sm leading-relaxed text-neutral-500">활동 기록이 여기에 표시됩니다.</p>
        </aside>
      </div>
    </main>
  );
}
