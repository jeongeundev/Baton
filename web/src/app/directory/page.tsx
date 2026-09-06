"use client";

import { useEffect, useState } from "react";

import NetworkOverview from "@/components/NetworkOverview";
import Spinner from "@/components/Spinner";
import { ApiError, getNetwork } from "@/lib/api";
import { loadSessionId } from "@/lib/session-storage";
import type { Network } from "@/types/api";

// 네트워크 상세는 메인이 아니라 여기에 산다 — 메인은 소개와 진입만 맡는다
export default function Page() {
  const [network, setNetwork] = useState<Network | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // 콘솔에서 등록한 Agent 는 그 세션 소유다 — 세션이 있으면 그것까지 포함해 읽는다
    getNetwork(loadSessionId())
      .then(setNetwork)
      .catch((caught: unknown) => {
        setError(caught instanceof ApiError ? caught.reason : "네트워크를 불러오지 못했습니다");
      });
  }, []);

  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      {error !== null ? (
        <p role="alert" className="text-sm text-red-400">{error}</p>
      ) : network === null ? (
        <div className="flex items-center gap-3 text-sm text-neutral-400">
          <Spinner />
          네트워크를 불러오는 중…
        </div>
      ) : (
        <NetworkOverview network={network} />
      )}
    </main>
  );
}
