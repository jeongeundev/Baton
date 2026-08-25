"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ApiError, startSession } from "@/lib/api";
import { clearSessionId, loadSessionId, saveSessionId } from "@/lib/session-storage";

export default function Page() {
  const router = useRouter();
  const [agreed, setAgreed] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [existingSessionId, setExistingSessionId] = useState<string | null>(null);

  useEffect(() => setExistingSessionId(loadSessionId()), []);

  async function handleStart() {
    if (!agreed || starting) return;
    setStarting(true);
    setError(null);
    try {
      const started = await startSession();
      saveSessionId(started.session_id);
      router.push(`/session/${started.session_id}`);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "세션을 시작하지 못했습니다");
      setStarting(false);
    }
  }

  function handleNewSession() {
    clearSessionId();
    setExistingSessionId(null);
  }

  return (
    <main className="mx-auto max-w-6xl space-y-8 px-6 py-10">
      {existingSessionId && (
        <section className="flex flex-wrap items-center gap-3 border-b border-neutral-800 pb-6">
          <Link
            href={`/session/${existingSessionId}`}
            className="rounded-lg bg-white px-4 py-2 text-sm font-medium text-black hover:bg-neutral-200"
          >
            진행 중인 세션 이어보기
          </Link>
          <button
            type="button"
            onClick={handleNewSession}
            className="text-sm text-neutral-500 hover:text-neutral-300"
          >
            새로 시작
          </button>
        </section>
      )}

      <section className="max-w-3xl space-y-3">
        <p className="text-sm font-medium text-blue-400">Baton · 금융 원스톱 에이전트 허브</p>
        <h1 className="text-2xl font-semibold text-white">당신 대신 뛰는 금융 릴레이</h1>
        <div className="space-y-1 text-sm leading-relaxed text-neutral-300">
          <p>2025년 보이스피싱 피해액은 8,255억원, 환급률은 22.4%에 불과합니다.</p>
          <p>피해 직후 여러 기관에 흩어진 절차와 시한을 피해자가 직접 챙기기 어렵습니다.</p>
          <p className="text-white">Baton은 행동 요령 안내가 아니라, 선별된 기관 절차의 병렬 실행을 돕습니다.</p>
        </div>
      </section>

      <section className="max-w-3xl rounded-lg border border-neutral-800 bg-[#141414] p-6">
        <div className="mb-6 space-y-2">
          <p className="text-sm font-medium text-neutral-400">마이데이터 전송요구 동의</p>
          <h2 className="text-lg font-semibold text-white">테스트 계정 연결</h2>
          <p className="text-sm leading-relaxed text-neutral-400">
            동의 후 모의 제공 기관이 인가코드를 발급하고, 허브가 필요한 정보를 한 번 수신합니다.
          </p>
        </div>

        <dl className="divide-y divide-neutral-800 border-y border-neutral-800 text-sm">
          <div className="grid gap-1 py-4 sm:grid-cols-[10rem_1fr]">
            <dt className="text-neutral-500">제공 기관</dt>
            <dd className="text-neutral-300">마이데이터 제공 기관 (모의)</dd>
          </div>
          <div className="grid gap-1 py-4 sm:grid-cols-[10rem_1fr]">
            <dt className="text-neutral-500">전송 요구 항목</dt>
            <dd className="text-neutral-300">계좌 목록 · 최근 거래내역 · 계좌주 정보</dd>
          </div>
          <div className="grid gap-1 py-4 sm:grid-cols-[10rem_1fr]">
            <dt className="text-neutral-500">이용 목적</dt>
            <dd className="text-neutral-300">이상거래 진단과 피해구제 신청서 조립</dd>
          </div>
          <div className="grid gap-1 py-4 sm:grid-cols-[10rem_1fr]">
            <dt className="text-neutral-500">보유·파기</dt>
            <dd className="text-neutral-300">
              요약만 암호화 저장하며 상세 거래는 허브가 보관하지 않습니다.
            </dd>
          </div>
          <div className="grid gap-1 py-4 sm:grid-cols-[10rem_1fr]">
            <dt className="text-neutral-500">화면 표시</dt>
            <dd className="text-neutral-300">수신한 정보는 마스킹된 값만 표시합니다.</dd>
          </div>
        </dl>

        <label className="mt-5 flex cursor-pointer items-start gap-3 text-sm text-neutral-300">
          <input
            type="checkbox"
            checked={agreed}
            onChange={(event) => setAgreed(event.target.checked)}
            className="mt-0.5 size-4 accent-blue-500"
          />
          위 전송 요구와 이용 목적, 보유·파기 방침을 확인하고 동의합니다.
        </label>

        {error && <p role="alert" className="mt-4 text-sm text-red-400">{error}</p>}

        <button
          type="button"
          disabled={!agreed || starting}
          onClick={handleStart}
          className="mt-5 rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:bg-neutral-700 disabled:text-neutral-400"
        >
          {starting ? "마이데이터 연결 중…" : "동의하고 테스트 계정으로 시작"}
        </button>
      </section>

      <section className="max-w-3xl border-t border-neutral-800 pt-6 text-sm leading-relaxed text-neutral-400">
        <p>
          심사자는 먼저 위에서 데모 세션을 시작한 뒤 기업 모드로 이동해 명의보호 에이전트를
          등록하고, 같은 세션의 사용자 모드로 돌아와 등록 효과를 확인할 수 있습니다.
        </p>
        <Link href="/corp" className="mt-2 inline-block text-blue-400 hover:text-blue-300">
          기업 모드로 이동 →
        </Link>
      </section>
    </main>
  );
}
