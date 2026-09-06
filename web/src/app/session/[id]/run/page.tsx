"use client";

import Link from "next/link";

import { ActivityPanel } from "@/components/ActivityPanel";
import AgentConversation from "@/components/AgentConversation";
import { useWorkspace } from "@/components/WorkspaceProvider";

// ④ 실행. 활동 패널은 지금 무슨 일이 일어나는지가 화면의 전부인 이 단계에만 둔다.
export default function RunPage() {
  const workspace = useWorkspace();

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(18rem,1fr)]">
      <section aria-label="협업 실행" className="space-y-4">
        <AgentConversation events={workspace.events} />
        {workspace.finished && (
          <Link
            href={`/session/${workspace.sessionId}/result`}
            className="inline-block rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700"
          >
            결과 보기
          </Link>
        )}
      </section>

      <aside>
        <ActivityPanel
          sessionId={workspace.sessionId}
          events={workspace.events}
          connected={workspace.connected}
        />
      </aside>
    </div>
  );
}
