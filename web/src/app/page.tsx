"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import NetworkOverview from "@/components/NetworkOverview";
import Spinner from "@/components/Spinner";
import { ApiError, getNetwork, startSession } from "@/lib/api";
import { clearSessionId, loadSessionId, saveSessionId } from "@/lib/session-storage";
import type { Network } from "@/types/api";

// 기관끼리 실제로 오가는 말이 이 서비스의 전부다 — 설명 문장보다 이 세 줄이 먼저 이해된다.
const PREVIEW = [
  { from: "허브", to: "은행A", line: "자동이체 출금계좌 해지를 요청했습니다", tone: "neutral" },
  { from: "은행A", to: "허브", line: "처리했습니다 — 접수번호 BANKA-20260906-0001", tone: "done" },
  { from: "은행A", to: "은행B", line: "기관끼리 직접 넘겼습니다 — 접수번호와 자동이체 3건 요약", tone: "relay" },
] as const;

const TONE: Record<string, string> = {
  neutral: "border-neutral-700",
  done: "border-emerald-800",
  relay: "border-blue-600",
};

export default function Page() {
  const router = useRouter();
  const [network, setNetwork] = useState<Network | null>(null);
  const [agreed, setAgreed] = useState(false);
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
            진행 중인 업무 이어보기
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

      <section className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-center">
        <div className="space-y-4">
          <p className="text-sm font-medium text-blue-400">Baton</p>
          <h1 className="text-3xl font-semibold leading-snug text-white">
            금융 기관의 AI 에이전트가<br />서로 요청해 일을 끝냅니다
          </h1>
          <p className="max-w-xl text-sm leading-relaxed text-neutral-300">
            은행을 옮기려면 지금은 고객이 두 은행을 각각 찾아가 같은 정보를 두 번 냅니다.
            기관마다 시스템이 나뉘어 있고, 서로 고객 데이터를 넘길 수 없기 때문입니다.
          </p>
          <p className="max-w-xl text-sm leading-relaxed text-neutral-300">
            Baton은 각 기관이 <span className="text-white">자기 AI 에이전트를 등록</span>하게 하고,
            그 <span className="text-white">에이전트끼리 직접 요청을 주고받아</span> 업무를 끝냅니다.
            고객 데이터는 각 기관 안에 남습니다 — 허브도 보지 않습니다.
          </p>

          <div className="flex flex-wrap gap-3 pt-2">
            <button
              type="button"
              disabled={starting}
              onClick={() => void go(() => "/corp")}
              className="rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:bg-neutral-700 disabled:text-neutral-400"
            >
              기관으로 에이전트 등록해보기
            </button>
            <a
              href="#try"
              className="rounded-lg border border-neutral-700 px-4 py-3 text-sm font-medium text-neutral-200 hover:border-neutral-500"
            >
              에이전트끼리 일하는 것 보기
            </a>
          </div>
        </div>

        <ol aria-label="주고받는 예시" className="space-y-3 rounded-lg border border-neutral-800 bg-[#141414] p-6">
          {PREVIEW.map((turn) => (
            <li key={turn.line} className={`border-l-2 pl-4 ${TONE[turn.tone]}`}>
              <p className="text-xs text-neutral-500">
                <span className="text-neutral-300">{turn.from}</span>
                <span aria-hidden="true"> → </span>
                <span className="text-neutral-300">{turn.to}</span>
              </p>
              <p className="mt-1 text-sm text-neutral-200">{turn.line}</p>
            </li>
          ))}
          <li className="pt-2 text-xs leading-relaxed text-neutral-500">
            계좌번호 · 잔액 · 거래내역은 넘어가지 않습니다. 은행B가 받는 것은 접수번호와 건수뿐입니다.
          </li>
        </ol>
      </section>

      {network === null ? (
        <div className="flex items-center gap-3 text-sm text-neutral-400">
          <Spinner />
          네트워크를 불러오는 중…
        </div>
      ) : (
        <NetworkOverview network={network} />
      )}

      <section className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
        <h2 className="text-sm font-medium text-neutral-400">아무나 등록되지 않습니다</h2>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-neutral-300">
          에이전트를 하나의 AI에 연결해 데이터를 넘기는 방식(MCP)과 달리, 이 네트워크에서
          기관은 자기 데이터를 열지 않습니다. 각 기관은 자신이 수행할 능력만 광고하고,
          요청받은 항목만 받고, 결과만 돌려줍니다.
        </p>
        <dl className="mt-4 grid gap-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-neutral-500">등록</dt>
            <dd className="mt-1 text-neutral-300">인증된 기관만 — 카드 검증을 통과해야 합니다</dd>
          </div>
          <div>
            <dt className="text-neutral-500">능력</dt>
            <dd className="mt-1 text-neutral-300">공개 어휘로 선언한 능력만 위임됩니다</dd>
          </div>
          <div>
            <dt className="text-neutral-500">정보</dt>
            <dd className="mt-1 text-neutral-300">
              기관이 요구한 항목만 전달되고 나머지는 마스킹됩니다
            </dd>
          </div>
          <div>
            <dt className="text-neutral-500">기록</dt>
            <dd className="mt-1 text-neutral-300">누가 어떤 정보를 받았는지 모두 남습니다</dd>
          </div>
        </dl>
      </section>

      <section id="try" className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
        <h2 className="text-lg font-semibold text-white">사용자 입장에서 확인해 보기</h2>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-neutral-400">
          마이데이터로 계좌를 연결하면, 위 네트워크가 어떤 업무를 대신 처리할 수 있는지
          실제 데이터로 판단합니다. 연결한 정보는 요약만 저장하고 상세 거래는 보관하지 않습니다.
        </p>

        <label className="mt-5 flex cursor-pointer items-start gap-3 text-sm text-neutral-300">
          <input
            type="checkbox"
            checked={agreed}
            onChange={(event) => setAgreed(event.target.checked)}
            className="mt-0.5 size-4 accent-blue-500"
          />
          마이데이터 전송요구(계좌 목록 · 거래내역 · 계좌주 정보)와 이용 목적에 동의합니다.
        </label>

        {error && <p role="alert" className="mt-4 text-sm text-red-400">{error}</p>}

        <button
          type="button"
          disabled={!agreed || starting}
          onClick={() => void go((sessionId) => `/session/${sessionId}`)}
          className="mt-5 rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:bg-neutral-700 disabled:text-neutral-400"
        >
          {starting ? "마이데이터 연결 중…" : "마이데이터 연결하고 확인하기"}
        </button>
      </section>
    </main>
  );
}
