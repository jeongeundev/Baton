"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { loadSessionId } from "@/lib/session-storage";

// 세션은 브라우저에만 있다 — 서버 렌더 시점에는 알 수 없으므로 붙은 뒤에 링크를 정한다
export default function TopNav() {
  const [sessionId, setSessionId] = useState<string | null>(null);
  useEffect(() => setSessionId(loadSessionId()), []);

  const workspace = sessionId === null ? "/" : `/workspace/${sessionId}`;

  return (
    <nav
      aria-label="주요 화면"
      className="border-b border-neutral-200 bg-white"
    >
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-6 px-6 py-3 text-sm">
        <Link href="/" className="font-medium text-neutral-900">Baton</Link>
        <Link href={workspace} className="text-neutral-600 hover:text-neutral-800">Workspace</Link>
        <Link href="/corp" className="text-neutral-600 hover:text-neutral-800">기관 콘솔</Link>
      </div>
    </nav>
  );
}
