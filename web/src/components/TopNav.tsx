"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { loadSessionId } from "@/lib/session-storage";

// 세션은 브라우저에만 있다 — 서버 렌더 시점에는 알 수 없으므로 붙은 뒤에 링크를 정한다
export default function TopNav() {
  const [sessionId, setSessionId] = useState<string | null>(null);
  useEffect(() => setSessionId(loadSessionId()), []);

  const workspace = sessionId === null ? "/" : `/session/${sessionId}`;

  return (
    <nav
      aria-label="주요 화면"
      className="border-b border-neutral-800 bg-[#0a0a0a]"
    >
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-6 px-6 py-3 text-sm">
        <Link href="/" className="font-medium text-white">Baton</Link>
        <Link href="/directory" className="text-neutral-400 hover:text-neutral-200">Agent 디렉토리</Link>
        <Link href={workspace} className="text-neutral-400 hover:text-neutral-200">Workspace</Link>
        <Link href="/corp" className="text-neutral-400 hover:text-neutral-200">기관 콘솔</Link>
      </div>
    </nav>
  );
}
