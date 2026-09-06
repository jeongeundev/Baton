"use client";

import { ActivityPanel } from "@/components/ActivityPanel";
import AskBrain from "@/components/AskBrain";
import CompletionSummary from "@/components/CompletionSummary";
import { useWorkspace } from "@/components/WorkspaceProvider";

// ⑤ 결과와 기록. 무엇이 실제로 바뀌었는지와, 그 근거를 물어볼 자리다.
export default function ResultPage() {
  const workspace = useWorkspace();

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(18rem,1fr)]">
      <section aria-label="협업 결과" className="space-y-4">
        <CompletionSummary works={workspace.state.works} />
        <AskBrain
          sessionId={workspace.sessionId}
          remaining={workspace.state.session.llm_calls_remaining}
          onRemainingChange={workspace.updateRemaining}
        />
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
