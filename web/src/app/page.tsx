"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ApiError, startSession } from "@/lib/api";
import { loadSessionId, saveSessionId } from "@/lib/session-storage";

// Home 은 Baton 이 무엇인지 한 문장으로 알리고, 두 사용자 중 어느 쪽인지만 고르게 한다.
// 대표 경험은 상담 협업이다 — 여러 금융사 AI 에 한 번에 묻고 결과를 잇는 것. 실행 위임은
// 같은 네트워크 위에서 열리는 다음 단계라 아래에 따로 둔다.
export default function Page() {
  const router = useRouter();
  const [openSessionId, setOpenSessionId] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 세션은 브라우저에만 있다 — 서버 렌더 시점에는 알 수 없으므로 붙은 뒤에 확인한다
  useEffect(() => setOpenSessionId(loadSessionId()), []);

  async function open(): Promise<void> {
    if (opening) return;
    setOpening(true);
    setError(null);
    try {
      // 상담에는 마이데이터가 필요 없다 — 받지 않는 세션으로 연다
      const started = await startSession(false);
      saveSessionId(started.session_id);
      router.push(`/workspace/${started.session_id}`);
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.reason : "Workspace 를 열지 못했습니다.");
      setOpening(false);
    }
  }

  return (
    <main className="mx-auto max-w-6xl px-6 py-24">
      <div className="max-w-2xl">
        <h1 className="text-6xl font-semibold tracking-tight text-neutral-900">BATON</h1>
        <p className="mt-5 text-xl leading-snug text-neutral-900">
          여러 금융회사의 AI 가 하나의 목적을 나눠 맡고,
          <br />
          Baton 이 그 결과를 이어 붙입니다.
        </p>
      </div>

      {/* 두 사용자를 대등하게 둔다 — 한쪽이 하단 링크로 밀리면 흐름이 하나로 읽힌다 */}
      <div className="mt-12 grid gap-4 md:grid-cols-2">
        <section
          aria-label="금융소비자"
          className="flex flex-col rounded-lg border border-neutral-200 bg-white p-6"
        >
          <h2 className="text-sm font-medium text-neutral-900">금융소비자</h2>
          <p className="mt-2 flex-1 text-pretty text-sm leading-relaxed text-neutral-600">
            찾는 것을 그대로 쓰면 고른 금융사 AI 들이 각자 자기 회사 상품만 보고 답합니다. Baton
            이 그 답을 모아 비교하고, 조건을 바꾸거나 회사를 빼면 다시 물어봅니다.
          </p>
          <div className="mt-6 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => void open()}
              disabled={opening}
              className="rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700 disabled:bg-neutral-400"
            >
              {opening ? "여는 중…" : "금융 AI Workspace 열기"}
            </button>
            {openSessionId !== null && (
              <Link
                href={`/workspace/${openSessionId}`}
                className="rounded-lg border border-neutral-300 px-4 py-3 text-sm text-neutral-700 hover:border-neutral-400"
              >
                진행 중인 Workspace 열기
              </Link>
            )}
          </div>
          {error !== null && (
            <p role="alert" className="mt-3 text-sm text-red-700">
              {error}
            </p>
          )}
        </section>

        <section
          aria-label="금융기관"
          className="flex flex-col rounded-lg border border-neutral-200 bg-white p-6"
        >
          <h2 className="text-sm font-medium text-neutral-900">금융기관</h2>
          <p className="mt-2 flex-1 text-pretty text-sm leading-relaxed text-neutral-600">
            우리 회사의 AI 서비스를 등록하면 그 순간부터 사용자의 질문이 우리에게도 옵니다. 어떤
            요청이 들어왔고 무엇을 전달받았는지는 콘솔에서 확인합니다.
          </p>
          <div className="mt-6">
            <Link
              href="/corp"
              className="inline-block rounded-lg border border-neutral-300 px-4 py-3 text-sm text-neutral-700 hover:border-neutral-400"
            >
              기관 콘솔 열기
            </Link>
          </div>
        </section>
      </div>

      {/* 실행 위임은 같은 등록·동의·감사 위에서 열리는 다음 단계다 — 대표 흐름과 섞지 않는다 */}
      <p className="mt-8 text-sm text-neutral-500">
        업무 실행까지 맡기는 Agent 위임 흐름은{" "}
        <Link href="/connect" className="text-neutral-700 underline underline-offset-4">
          마이데이터를 연결해
        </Link>{" "}
        따로 살펴볼 수 있습니다.
      </p>
    </main>
  );
}
