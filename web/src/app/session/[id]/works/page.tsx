"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";

import CollaborationCatalog from "@/components/CollaborationCatalog";
import MyAgentsPanel from "@/components/MyAgentsPanel";
import { useWorkspace } from "@/components/WorkspaceProvider";

// ② 고른 조합으로 무엇이 성립하는가. 내 Agent 패널은 고르는 일이 남아 있는 이 화면까지만 둔다.
export default function WorksPage() {
  const workspace = useWorkspace();
  const router = useRouter();

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(18rem,1fr)]">
      <section aria-label="협업 진행" className="space-y-4">
        <CollaborationCatalog
          workflows={workspace.state.network.workflows}
          cards={workspace.state.diagnosis.cards}
          selected={workspace.agents}
          onPreview={(workflowId) => {
            workspace.preview(workflowId);
            router.push(`/session/${workspace.sessionId}/consent`);
          }}
        />
        <Link
          href={`/session/${workspace.sessionId}/diagnosis`}
          className="inline-block rounded-lg border border-neutral-300 px-4 py-3 text-sm text-neutral-700 hover:border-neutral-400"
        >
          Agent 더 고르기
        </Link>
      </section>

      <aside>
        <MyAgentsPanel
          agents={workspace.state.network.agents}
          selected={workspace.agents}
          locked={workspace.consentGranted}
          onRemove={(agentId) => workspace.chooseAgents(workspace.agents.filter((id) => id !== agentId))}
        />
      </aside>
    </div>
  );
}
