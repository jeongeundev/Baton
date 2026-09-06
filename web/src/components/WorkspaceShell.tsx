"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import type { InputRequiredInboxItem } from "@/types/api";

import Inbox from "./Inbox";
import InputRequestCard from "./InputRequestCard";
import PoliceReportForm from "./PoliceReportForm";
import { useWorkspace } from "./WorkspaceProvider";

// 단계마다 화면이 갈린다 — 주소가 곧 단계다. 어느 단계까지 열렸는지는 서버가 아는 진행이
// 정하므로, 아직 근거가 없는 단계는 링크가 아니라 비활성 표시로 둔다.
export const STAGES = [
  { slug: "diagnosis", label: "금융정보·Agent 구성" },
  { slug: "works", label: "가능한 협업" },
  { slug: "consent", label: "미리보기·승인" },
  { slug: "run", label: "실행" },
  { slug: "result", label: "결과·기록" },
] as const;

export type StageSlug = (typeof STAGES)[number]["slug"];

/** 서버가 아는 진행까지만 단계를 연다 — Agent 를 골랐다는 사실만으로 앞서 가지 않는다. */
export function furthestStage(workspace: {
  agents: string[];
  selectedWorkflowId: string | null;
  dispatched: boolean;
  finished: boolean;
}): number {
  if (workspace.finished) return 4;
  if (workspace.dispatched) return 3;
  if (workspace.selectedWorkflowId !== null) return 2;
  return workspace.agents.length > 0 ? 1 : 0;
}

function StageNav({ current, furthest, sessionId }: { current: number; furthest: number; sessionId: string }) {
  return (
    <ol aria-label="진행 단계" className="flex flex-wrap gap-2 text-xs">
      {STAGES.map((stage, index) => {
        const open = index <= furthest;
        const active = index === current;
        const className = active
          ? "rounded-md border border-blue-600 bg-blue-50 px-3 py-2 text-blue-800"
          : open
            ? "rounded-md border border-neutral-300 px-3 py-2 text-neutral-700 hover:border-neutral-400"
            : "rounded-md border border-neutral-200 px-3 py-2 text-neutral-400";
        return (
          <li key={stage.slug}>
            {open && !active ? (
              <Link href={`/session/${sessionId}/${stage.slug}`} className={className}>
                {index + 1}. {stage.label}
              </Link>
            ) : (
              <span aria-current={active ? "step" : undefined} className={className}>
                {index + 1}. {stage.label}
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** 각 단계 화면이 공유하는 것은 단계 표시와 인박스뿐이다 — 나머지는 그 단계 화면이 갖는다. */
export default function WorkspaceShell({ children }: { children: ReactNode }) {
  const workspace = useWorkspace();
  const router = useRouter();
  const pathname = usePathname();
  const [openPoliceWorkId, setOpenPoliceWorkId] = useState<string | null>(null);
  const [openInputWorkId, setOpenInputWorkId] = useState<string | null>(null);

  const furthest = furthestStage(workspace);
  const current = STAGES.findIndex((stage) => pathname.endsWith(`/${stage.slug}`));

  // 아직 근거가 없는 단계를 주소로 직접 열면 진행이 닿은 곳으로 돌려보낸다
  useEffect(() => {
    if (current > furthest) {
      router.replace(`/session/${workspace.sessionId}/${STAGES[furthest].slug}`);
    }
  }, [current, furthest, router, workspace.sessionId]);

  // 재개가 끝나면 서버 인박스에서 항목이 사라진다 — 카드는 그 사실을 따라 닫힌다
  const openInputRequest = workspace.state.inbox.find(
    (item): item is InputRequiredInboxItem => item.type === "input_required" && item.work_id === openInputWorkId,
  );

  return (
    <main className="mx-auto max-w-6xl space-y-6 px-6 py-8">
      <StageNav current={current} furthest={furthest} sessionId={workspace.sessionId} />

      <Inbox
        items={workspace.state.inbox}
        onOpenPoliceReport={setOpenPoliceWorkId}
        onOpenInputRequest={setOpenInputWorkId}
      />
      {openPoliceWorkId && <PoliceReportForm
        sessionId={workspace.sessionId}
        workId={openPoliceWorkId}
        onSubmitted={workspace.refresh}
      />}
      {openInputRequest && <InputRequestCard
        sessionId={workspace.sessionId}
        item={openInputRequest}
        onResolved={workspace.refresh}
      />}

      {children}
    </main>
  );
}
