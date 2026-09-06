import { readString } from "@/lib/detail";
import { agentName } from "@/lib/event-labels";
import type { Work } from "@/types/api";

const receipt = (work: Work) => readString(work.detail, "receipt_number");

type Outcome = { label: string; value: string | number };

// 라벨은 서버가 capability 에 선언한 것이다 — web 이 응답 키를 문장으로 재조립하지 않는다
function outcomes(work: Work): Outcome[] {
  const value = work.detail.outcome;
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is Outcome => (
    typeof item === "object"
    && item !== null
    && typeof (item as Outcome).label === "string"
    && ["string", "number"].includes(typeof (item as Outcome).value)
  ));
}

export default function CompletionSummary({ works }: { works: Work[] }) {
  const delegations = works.filter((work) => work.kind === "delegation");
  const filed = delegations.filter((work) => (
    (work.status === "filed" || work.status === "confirmed") && work.agent_id && receipt(work)
  ));
  const institutionCount = new Set(filed.map((work) => work.agent_id)).size;
  const allSucceeded = delegations.every((work) => work.status === "filed" || work.status === "confirmed");
  const deadline = works.find((work) => work.kind === "deadline" && work.status !== "confirmed");
  const changed = filed.filter((work) => outcomes(work).length > 0);

  return (
    <section aria-labelledby="completion-title" className="rounded-lg border border-neutral-200 bg-white p-6">
      <h2 id="completion-title" className="text-sm font-medium text-neutral-600">
        {allSucceeded ? "기관 위임 완료" : "기관 위임 결과"}
      </h2>
      <p className="mt-3 text-sm leading-relaxed text-neutral-700">
        {allSucceeded
          ? "각 기관에 따로 신청할 일을 승인 2번으로 끝냈습니다. 동의한 항목만 정해진 Agent 에게 전달했고, 무엇이 오갔는지는 아래와 활동 기록에 남습니다."
          : "일부 기관에서 처리가 끝나지 않았습니다. 실패한 항목은 아래 업무 목록에서 확인할 수 있습니다."}
      </p>
      <div className="mt-4 flex gap-4 text-lg font-semibold tabular-nums text-neutral-900">
        <p>처리한 기관 {institutionCount}곳</p>
        <p>접수번호 {filed.length}개</p>
      </div>

      {filed.length > 0 && <ul className="mt-3 space-y-2 text-sm text-neutral-700">
        {filed.map((work) => <li key={work.id} className="flex flex-wrap justify-between gap-2 border-t border-neutral-200 pt-2">
          <span>{agentName(work.agent_id!)}</span>
          <span className="tabular-nums text-neutral-900">{receipt(work)}</span>
        </li>)}
      </ul>}

      {changed.length > 0 && <section className="mt-5 rounded-lg border border-emerald-200 bg-emerald-950/30 p-4">
        <h3 className="text-xs font-medium text-emerald-700">실제로 바뀐 것</h3>
        <dl className="mt-2 space-y-2 text-sm">
          {changed.map((work) => <div key={work.id}>
            <dt className="text-xs text-neutral-500">{agentName(work.agent_id!)}</dt>
            {outcomes(work).map((item) => <dd key={item.label} className="flex flex-wrap justify-between gap-2 text-neutral-700">
              <span>{item.label}</span>
              <span className="font-semibold tabular-nums text-neutral-900">{item.value}</span>
            </dd>)}
          </div>)}
        </dl>
      </section>}

      {deadline && <div className="mt-5 border-l-2 border-red-500 pl-4">
        <p className="text-sm font-medium text-red-600">남은 시한</p>
        <p className="mt-1 text-sm text-neutral-700">신청서류(신분증 사본 포함) 제출 — 은행이 요청하면 사건사고사실확인원 추가</p>
        {deadline.due_at && <p className="mt-1 text-xs tabular-nums text-neutral-600">기한 {deadline.due_at}</p>}
      </div>}
    </section>
  );
}
