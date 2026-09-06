"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ApiError, startSession } from "@/lib/api";
import { saveSessionId } from "@/lib/session-storage";

// 실제 서비스라면 여기가 본인확인과 마이데이터 사업자 인증이 오는 자리다. 데모는 그 절차를
// 한 번의 연결 동의로 줄이되, 무엇을 가져오는지는 가져오기 전에 밝힌다 — 버튼 하나로 남의
// 금융정보가 화면에 나타나면 그것이 어디서 왔는지 알 수 없다.
const COLLECTED = [
  {
    label: "계좌 목록",
    detail: "마이데이터 표준 API 은행-001",
    purpose: "지금 처리할 수 있는 업무가 있는지 판정",
  },
  {
    label: "거래내역",
    detail: "마이데이터 표준 API 은행-004 · 최근 3개월",
    purpose: "자동이체·이상거래 진단의 근거",
  },
  {
    label: "계좌주 정보",
    detail: "이름 · 생년 · 연락처",
    purpose: "기관에 보낼 신청 항목을 채우는 데 사용",
  },
];

export default function ConnectPage() {
  const router = useRouter();
  const [connecting, setConnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function connect(): Promise<void> {
    if (connecting) return;
    setConnecting(true);
    setError(null);
    try {
      const started = await startSession();
      saveSessionId(started.session_id);
      router.push(`/session/${started.session_id}/diagnosis`);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.reason : "마이데이터를 연결하지 못했습니다");
      setConnecting(false);
    }
  }

  return (
    <main className="mx-auto max-w-6xl px-6 py-16">
      <div className="max-w-2xl">
        <h1 className="text-2xl font-semibold text-neutral-900">마이데이터 연결</h1>
        <p className="mt-3 text-sm leading-relaxed text-neutral-600">
          Workspace 는 내 금융정보를 근거로 처리할 수 있는 일을 찾습니다. 연결하면 아래 항목을
          조회합니다.
        </p>

        <section aria-label="조회 항목" className="mt-8 rounded-lg border border-neutral-200 bg-white p-6">
          <p className="text-sm font-medium text-neutral-900">연결 기관 · 은행A</p>
          <dl className="mt-4 divide-y divide-neutral-200">
            {COLLECTED.map((item) => (
              <div key={item.label} className="py-4 first:pt-0 last:pb-0">
                <dt className="text-sm font-medium text-neutral-800">{item.label}</dt>
                <dd className="mt-1 text-sm text-neutral-600">{item.detail}</dd>
                <dd className="mt-1 text-xs text-neutral-500">{item.purpose}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-5 border-t border-neutral-200 pt-4 text-xs leading-relaxed text-neutral-500">
            실제 계좌를 연결하지 않습니다. 누가 열어도 같은 합성 데이터가 들어오며, 응답 형식만
            마이데이터 표준 규격(v2)을 따릅니다. 허브는 상세 거래를 보관하지 않고 요약만 남깁니다.
          </p>
        </section>

        <div className="mt-8 flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={connecting}
            onClick={() => void connect()}
            className="rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700 disabled:cursor-not-allowed disabled:bg-neutral-200 disabled:text-neutral-400"
          >
            {connecting ? "연결하는 중…" : "연결하고 Workspace 만들기"}
          </button>
          <Link
            href="/"
            className="rounded-lg border border-neutral-300 px-4 py-3 text-sm text-neutral-700 hover:border-neutral-400"
          >
            돌아가기
          </Link>
        </div>

        {error && <p role="alert" className="mt-4 text-sm text-red-600">{error}</p>}
      </div>
    </main>
  );
}
