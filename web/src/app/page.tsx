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
          금융사마다 AI 를 찾아다니지 않습니다.
          <br />
          목적을 한 번 쓰면 여러 회사의 AI 가 나눠 맡고, Baton 이 결과를 이어 붙입니다.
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
            어느 금융사에 물어봐야 할지 고민하지 않아도 됩니다. 원하는 일을 말하면 Baton 이
            적합한 금융 AI 를 찾아 여러 금융사에 묻고, 그 결과를 한곳에서 이어 보여줍니다.
            조건을 바꾸거나 특정 금융사를 제외해 다시 물어볼 수도 있습니다.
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

      {/* 실행 위임은 같은 등록·동의·감사 위에서 열리는 다음 단계다 — 대표 흐름과 섞지 않는다.
          다만 문장 속 링크로 두면 지나친다. 두 갈래 아래에 제 영역을 주되, 흰 카드로 올리지
          않아 위계가 보이게 한다. */}
      <section
        aria-label="실행형 Agent 위임"
        className="mt-6 flex flex-wrap items-center justify-between gap-4 rounded-lg border border-dashed border-neutral-300 p-6"
      >
        <div className="max-w-xl">
          <h2 className="text-sm font-medium text-neutral-900">
            실행형 Agent 위임 <span className="font-normal text-neutral-500">— 확장 단계</span>
          </h2>
          <p className="mt-2 text-pretty text-sm leading-relaxed text-neutral-600">
            상담을 넘어 업무 실행까지 맡기는 흐름입니다. 마이데이터를 연결해 지금 처리할 수 있는
            일을 진단하고, 동의한 범위 안에서만 여러 기관 Agent 에 위임합니다.
          </p>
        </div>
        <Link
          href="/connect"
          className="rounded-lg border border-neutral-300 px-4 py-3 text-sm text-neutral-700 hover:border-neutral-400"
        >
          마이데이터 연결하고 시작
        </Link>
      </section>
    </main>
  );
}
