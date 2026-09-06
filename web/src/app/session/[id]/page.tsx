"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { STAGES, furthestStage } from "@/components/WorkspaceShell";
import { useWorkspace } from "@/components/WorkspaceProvider";

// 주소가 곧 단계이므로 세션 뿌리에는 화면이 없다 — 진행이 닿은 단계로 보낸다
export default function SessionIndex() {
  const workspace = useWorkspace();
  const router = useRouter();

  useEffect(() => {
    router.replace(`/session/${workspace.sessionId}/${STAGES[furthestStage(workspace)].slug}`);
  }, [router, workspace]);

  return null;
}
