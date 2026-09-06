"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ApiError, startSession } from "@/lib/api";
import { loadSessionId, saveSessionId } from "@/lib/session-storage";

// Home 은 Baton 이 무엇인지 한 문장으로 알리고 Workspace 로 보내는 일만 한다. 등록 Agent 와
// capability 는 /directory, 선택·동의·실행은 /session/[id], 기관 등록은 /corp 가 맡는다 —
// 여기서 그 화면들의 내용을 다시 요약하지 않는다. 그래서 네트워크도 읽지 않는다.
export default function Page() {
  const router = useRouter();
  const [openSessionId, setOpenSessionId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 세션은 브라우저에만 있다 — 서버 렌더 시점에는 알 수 없으므로 붙은 뒤에 확인한다
  useEffect(() => setOpenSessionId(loadSessionId()), []);

  // 이어가기는 옆의 링크가 맡는다 — "만들기"가 기존 세션을 열면 라벨이 거짓말이 된다
  async function create(): Promise<void> {
    if (creating) return;
    setCreating(true);
    setError(null);
    try {
      const started = await startSession();
      saveSessionId(started.session_id);
      router.push(`/session/${started.session_id}`);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "Workspace 를 만들지 못했습니다");
      setCreating(false);
    }
  }

  // 좁은 것은 글줄 폭이지 화면이 아니다 — 상단 nav 와 같은 축에서 시작해 도구처럼 읽히게 한다
  return (
    <main className="mx-auto max-w-6xl px-6 py-24">
      <div className="max-w-xl">
        <h1 className="text-2xl font-semibold leading-snug text-white">
          필요한 금융 Agent를 고르면,
          <br />
          함께 처리할 수 있는 일을 찾아줍니다.
        </h1>
        <p className="mt-4 text-sm leading-relaxed text-neutral-300">
          은행·금융기관의 Agent를 하나의 Workspace에 모아 역할을 나누고, 필요한 정보와 실행 범위를
          확인한 뒤 함께 처리합니다.
        </p>

        <div className="mt-8 flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={creating}
            onClick={() => void create()}
            className="rounded-lg bg-white px-4 py-3 text-sm font-medium text-black hover:bg-neutral-200 disabled:cursor-not-allowed disabled:bg-neutral-700 disabled:text-neutral-400"
          >
            Workspace 만들기
          </button>
          {openSessionId !== null && (
            <Link
              href={`/session/${openSessionId}`}
              className="rounded-lg border border-neutral-700 px-4 py-3 text-sm text-neutral-300 hover:border-neutral-500"
            >
              진행 중인 Workspace 열기
            </Link>
          )}
        </div>

        {error && <p role="alert" className="mt-4 text-sm text-red-400">{error}</p>}

        <div className="mt-16 flex flex-col items-start gap-3 border-t border-neutral-800 pt-6 text-sm">
          <Link href="/directory" className="text-blue-400 hover:text-blue-300">
            Agent 디렉토리 보기 →
          </Link>
          <Link href="/corp" className="text-blue-400 hover:text-blue-300">
            기관 콘솔 →
          </Link>
        </div>
      </div>
    </main>
  );
}
