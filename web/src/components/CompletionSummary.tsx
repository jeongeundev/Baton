import { agentName } from "@/lib/event-labels";
import type { Work } from "@/types/api";

function receipt(work: Work): string | null {
  const value = work.detail.receipt_number;
  return typeof value === "string" && value ? value : null;
}

export default function CompletionSummary({ works }: { works: Work[] }) {
  const delegations = works.filter((work) => work.kind === "delegation");
  const filed = delegations.filter((work) => (
    (work.status === "filed" || work.status === "confirmed") && work.agent_id && receipt(work)
  ));
  const institutionCount = new Set(filed.map((work) => work.agent_id)).size;
  const allSucceeded = delegations.every((work) => work.status === "filed" || work.status === "confirmed");
  const deadline = works.find((work) => work.kind === "deadline" && work.status !== "confirmed");

  return (
    <section aria-labelledby="completion-title" className="rounded-lg border border-neutral-800 bg-[#141414] p-6">
      <h2 id="completion-title" className="text-sm font-medium text-neutral-400">{allSucceeded ? "긴급 대응 실행 완료" : "긴급 대응 실행 결과"}</h2>
      <p className="mt-3 text-sm leading-relaxed text-neutral-300">
        기존에는 4개 기관에 각각 전화·방문해 수 시간~수일이 걸리고 시한을 놓치면 환급이 불가능할 수 있습니다. {allSucceeded ? "허브에서는 진단 후 승인 2번으로 수 분 내 전 기관 접수를 진행합니다." : "허브에서는 진단 후 승인 2번으로 여러 기관 접수를 진행하며, 실패 항목은 Work에서 확인할 수 있습니다."}
      </p>
      <div className="mt-4 flex gap-4 text-lg font-semibold tabular-nums text-white">
        <p>접수된 기관 {institutionCount}곳</p>
        <p>접수번호 {filed.length}개</p>
      </div>
      {filed.length > 0 && <ul className="mt-3 space-y-2 text-sm text-neutral-300">
        {filed.map((work) => <li key={work.id} className="flex flex-wrap justify-between gap-2 border-t border-neutral-800 pt-2">
          <span>{agentName(work.agent_id!)}</span>
          <span className="tabular-nums text-white">{receipt(work)}</span>
        </li>)}
      </ul>}
      {deadline && <div className="mt-5 border-l-2 border-red-500 pl-4">
        <p className="text-sm font-medium text-red-400">남은 시한</p>
        <p className="mt-1 text-sm text-neutral-300">신청서류(신분증 사본 포함) 제출 — 은행이 요청하면 사건사고사실확인원 추가</p>
        {deadline.due_at && <p className="mt-1 text-xs tabular-nums text-neutral-400">기한 {deadline.due_at}</p>}
      </div>}
    </section>
  );
}
