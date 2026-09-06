"use client";

import Link from "next/link";
import { useState } from "react";

import AgentPicker from "@/components/AgentPicker";
import DiagnosisSummary from "@/components/DiagnosisSummary";
import ProfileSummary from "@/components/ProfileSummary";
import { useWorkspace } from "@/components/WorkspaceProvider";

// ① 진단이 Agent 선택보다 먼저다 — 어떤 Agent 가 필요한지 정하는 근거가 진단이다.
export default function DiagnosisPage() {
  const workspace = useWorkspace();
  const [profileOpen, setProfileOpen] = useState(false);
  const { profile } = workspace.state.session;

  return (
    <div className="space-y-6">
      {/* 프로필 상세는 이 화면에만 있고, 그중에서도 펼쳐야 보인다 — 매 단계에 늘 붙어 있으면
          정작 그 단계에서 해야 할 일이 묻힌다 */}
      <section aria-label="내 금융정보" className="rounded-lg border border-neutral-200 bg-white p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-neutral-700">
            {profile.institution_name} · 계좌 {profile.accounts.length}개 · 거래 {profile.transaction_count}건
          </p>
          <button
            type="button"
            onClick={() => setProfileOpen((open) => !open)}
            className="text-sm text-blue-600 hover:text-blue-700"
          >
            {profileOpen ? "접기" : "자세히"}
          </button>
        </div>
        {profileOpen && <div className="mt-5 border-t border-neutral-200 pt-5">
          <ProfileSummary profile={profile} />
        </div>}
      </section>

      <DiagnosisSummary cards={workspace.state.diagnosis.cards} />
      <AgentPicker
        agents={workspace.state.network.agents}
        selected={workspace.agents}
        onChange={workspace.chooseAgents}
      />

      {workspace.agents.length > 0 && (
        <Link
          href={`/session/${workspace.sessionId}/works`}
          className="inline-block rounded-lg bg-neutral-900 px-4 py-3 text-sm font-medium text-white hover:bg-neutral-700"
        >
          가능한 협업 보기
        </Link>
      )}
    </div>
  );
}
