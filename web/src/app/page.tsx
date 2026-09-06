"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import NetworkOverview from "@/components/NetworkOverview";
import Spinner from "@/components/Spinner";
import { ApiError, getNetwork, startSession } from "@/lib/api";
import { clearSessionId, loadSessionId, saveSessionId } from "@/lib/session-storage";
import type { Network } from "@/types/api";

// server/mydata 의 합성 데이터는 고정이다. 무엇이 들어오는지 누르기 전에 알리려고 여기에 적는다 —
// 실제 값은 세션을 연 뒤 프로필 요약과 진단 카드가 서버 응답으로 다시 보여준다.
const DEMO_PROFILE = [
  "은행A · 계좌 2개 · 최근 거래 26건",
  "자동이체 3건 · 월 1,118,000원",
] as const;

export default function Page() {
  const router = useRouter();
  const [network, setNetwork] = useState<Network | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [existingSessionId, setExistingSessionId] = useState<string | null>(null);

  useEffect(() => {
    const stored = loadSessionId();
    setExistingSessionId(stored);
    // 세션이 있으면 그 세션이 등록한 기관까지 포함한 네트워크를 본다
    getNetwork(stored)
      .then(setNetwork)
      .catch((caught: unknown) => {
        setError(caught instanceof ApiError ? caught.reason : "네트워크를 불러오지 못했습니다");
      });
  }, []);

  // 등록은 그 세션 소유다. 콘솔과 사용자 화면이 서로 다른 세션을 쓰면 콘솔에서 등록한 기관이
  // 사용자 화면에서 사라지므로, 어느 쪽으로 먼저 들어가든 세션 하나를 함께 쓴다.
  async function ensureSession(): Promise<string> {
    const stored = loadSessionId();
    if (stored !== null) return stored;
    const started = await startSession();
    saveSessionId(started.session_id);
    return started.session_id;
  }

  async function go(destination: (sessionId: string) => string): Promise<void> {
    if (starting) return;
    setStarting(true);
    setError(null);
    try {
      router.push(destination(await ensureSession()));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "세션을 시작하지 못했습니다");
      setStarting(false);
    }
  }

  return (
    <main className="mx-auto max-w-6xl space-y-12 px-6 py-10">
      {existingSessionId && (
        <section className="flex flex-wrap items-center gap-3 border-b border-neutral-800 pb-6">
          <Link
            href={`/session/${existingSessionId}`}
            className="rounded-lg bg-white px-4 py-2 text-sm font-medium text-black hover:bg-neutral-200"
          >
            진행 중인 Workspace 열기
          </Link>
          <button
            type="button"
            onClick={() => {
              clearSessionId();
              setExistingSessionId(null);
            }}
            className="text-sm text-neutral-500 hover:text-neutral-300"
          >
            새로 시작
          </button>
        </section>
      )}

      {/* 디렉토리가 첫 화면이다 — 설명 문단 대신 한 줄만 두고 등록된 Agent 를 바로 보여준다 */}
      <p className="max-w-3xl text-sm leading-relaxed text-neutral-400">
        인증 기관의 Agent 가 능력을 등록하고, 필요한 데이터만 정해진 Agent 에게 전달하며,
        전달 내역을 기록합니다.
      </p>

      {network === null ? (
        <div className="flex items-center gap-3 text-sm text-neutral-400">
          <Spinner />
          네트워크를 불러오는 중…
        </div>
      ) : (
        <NetworkOverview network={network} />
      )}

      <section id="start" className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
        <h2 className="text-lg font-semibold text-white">내 Workspace 시작하기</h2>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-neutral-400">
          데모 프로필 하나를 불러옵니다. 실제 계좌를 연결하지 않으며, 마이데이터 표준 API 규격을
          따르는 합성 데이터입니다. 이 프로필을 근거로 어떤 협업이 성립하는지 확인할 수 있습니다.
        </p>

        <dl className="mt-5 max-w-md rounded-lg border border-neutral-800 bg-neutral-900 p-4 text-sm">
          <dt className="text-xs text-neutral-500">불러올 데이터</dt>
          <dd className="mt-2 space-y-1 text-neutral-300">
            {DEMO_PROFILE.map((line) => <p key={line}>{line}</p>)}
          </dd>
        </dl>

        {error && <p role="alert" className="mt-4 text-sm text-red-400">{error}</p>}

        <button
          type="button"
          disabled={starting}
          onClick={() => void go((sessionId) => `/session/${sessionId}`)}
          className="mt-5 rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:bg-neutral-700 disabled:text-neutral-400"
        >
          {starting ? "데모 프로필 불러오는 중…" : "데모 프로필로 Workspace 열기"}
        </button>
      </section>

      <section className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
        <h2 className="text-lg font-semibold text-white">기관이신가요?</h2>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-neutral-400">
          Agent Card 를 등록하면 디렉토리에 오르고, 사용자의 Workspace 에서 선택할 수 있게 됩니다.
        </p>
        <button
          type="button"
          disabled={starting}
          onClick={() => void go(() => "/corp")}
          className="mt-5 rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:bg-neutral-700 disabled:text-neutral-400"
        >
          기관으로 Agent 등록하기
        </button>
      </section>
    </main>
  );
}
