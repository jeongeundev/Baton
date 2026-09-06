"use client";

import { useRouter } from "next/navigation";

import ConsentCard from "@/components/ConsentCard";
import MandateCard from "@/components/MandateCard";
import { useWorkspace } from "@/components/WorkspaceProvider";

// ③ 동의 범위가 곧 실행 범위다. 이 화면에는 그 판단에 필요한 것만 둔다.
export default function ConsentPage() {
  const workspace = useWorkspace();
  const router = useRouter();
  const card = workspace.state.diagnosis.cards.find(
    (item) => item.card.workflow_id === workspace.selectedWorkflowId,
  );

  if (!card) {
    return (
      <p className="text-sm text-neutral-600">
        미리보기할 협업이 없습니다. 가능한 협업에서 하나를 고르세요.
      </p>
    );
  }

  return (
    <section aria-label="협업 승인" className="space-y-4">
      <div id="consent-card" tabIndex={-1}>
        <ConsentCard
          sessionId={workspace.sessionId}
          workflowId={card.card.workflow_id}
          approved={workspace.consentApproved}
          initialCard={workspace.state.consentCard ?? undefined}
          onLoaded={workspace.setConsentCard}
          onGranted={workspace.refresh}
          onRevoked={workspace.refresh}
        />
      </div>
      {workspace.state.consentCard && workspace.consentApproved && (
        <div id="mandate-card" tabIndex={-1}>
          <MandateCard
            sessionId={workspace.sessionId}
            steps={workspace.state.consentCard.scope.steps}
            hasMandate={workspace.hasMandate}
            dispatched={workspace.dispatched}
            finished={workspace.finished}
            expiresAt={workspace.mandateExpiry}
            onDispatched={() => {
              workspace.markDispatched();
              workspace.refresh();
              router.push(`/session/${workspace.sessionId}/run`);
            }}
            onRevoked={workspace.refresh}
          />
        </div>
      )}
    </section>
  );
}
