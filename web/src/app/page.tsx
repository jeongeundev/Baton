"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { loadSessionId } from "@/lib/session-storage";

// Home 은 Baton 이 무엇인지 한 문장으로 알리고, 두 사용자 중 어느 쪽인지만 고르게 한다.
// 소비자는 /session/[id] 에서 진단·선택·동의·실행을, 기관은 /corp 에서 네트워크 현황·등록·
// 요청 처리를 한다 — 여기서 그 화면들의 내용을 다시 요약하지 않으므로 네트워크도 읽지 않는다.
export default function Page() {
  const [openSessionId, setOpenSessionId] = useState<string | null>(null);

  // 세션은 브라우저에만 있다 — 서버 렌더 시점에는 알 수 없으므로 붙은 뒤에 확인한다
  useEffect(() => setOpenSessionId(loadSessionId()), []);

  // 좁은 것은 글줄 폭이지 화면이 아니다 — 상단 nav 와 같은 축에서 시작해 도구처럼 읽히게 한다
  return (
    <main className="mx-auto max-w-6xl px-6 py-24">
      <div className="max-w-2xl">
        <h1 className="text-6xl font-semibold tracking-tight text-neutral-900">BATON</h1>
        <p className="mt-5 text-xl leading-snug text-neutral-900">
          금융기관 Agent 가 서로를 이어받아
          <br />
          하나의 금융업무를 끝냅니다.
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
            내 금융상황 진단을 보고 필요한 Agent 를 Workspace 에 모읍니다. 그 조합으로 성립하는
            협업을 고르고, 전달 범위에 동의한 만큼만 실행됩니다.
          </p>
          <div className="mt-6 flex flex-wrap items-center gap-3">
            {/* 금융정보를 가져오기 전에 무엇을 가져오는지 밝히는 화면을 거친다 */}
            <Link
              href="/connect"
              className="rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700"
            >
              마이데이터 연결하고 시작
            </Link>
            {openSessionId !== null && (
              <Link
                href={`/session/${openSessionId}`}
                className="rounded-lg border border-neutral-300 px-4 py-3 text-sm text-neutral-700 hover:border-neutral-400"
              >
                진행 중인 Workspace 열기
              </Link>
            )}
          </div>
        </section>

        <section
          aria-label="금융기관"
          className="flex flex-col rounded-lg border border-neutral-200 bg-white p-6"
        >
          <h2 className="text-sm font-medium text-neutral-900">금융기관</h2>
          <p className="mt-2 flex-1 text-pretty text-sm leading-relaxed text-neutral-600">
            네트워크에 어떤 Agent 가 등록됐고 어느 능력이 비어 있는지 확인합니다. 우리 Agent 를
            등록하면 그 자리를 맡고, 위임된 요청을 콘솔에서 처리합니다.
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
    </main>
  );
}
