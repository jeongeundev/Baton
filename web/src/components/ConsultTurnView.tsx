import { constraintSummary } from "@/lib/consult-labels";
import type { ConsultTurn } from "@/types/api";

import AdvisorAnswerCard from "./AdvisorAnswerCard";

// 한 턴 = 사용자의 한 마디 + 허브가 그것을 나눈 결과 + 각 기관의 답 + 종합.
// 라우팅 카드를 답보다 먼저 두는 이유는, 이 화면의 주장이 "여러 챗봇을 나열했다"가 아니라
// "하나의 목적을 기관별 요청으로 갈랐다"이기 때문이다.
export default function ConsultTurnView({ turn }: { turn: ConsultTurn }) {
  const conditions = constraintSummary(turn.plan.constraints);

  return (
    <section aria-label={`${turn.seq}번째 대화`} className="space-y-3">
      <p className="ml-auto max-w-2xl rounded-lg bg-neutral-900 px-4 py-3 text-sm leading-relaxed text-white">
        {turn.message}
      </p>

      <div className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3">
        <h3 className="text-xs font-medium text-blue-900">Baton 이 이렇게 나눴습니다</h3>
        <p className="mt-1 text-sm leading-relaxed text-neutral-800">{turn.plan.goal}</p>
        {conditions.length > 0 && (
          <p className="mt-1 text-xs text-neutral-600">조건 · {conditions.join(" / ")}</p>
        )}
        <p className="mt-2 text-xs text-neutral-700">
          {turn.plan.action === "compare"
            ? "이미 받은 결과만으로 정리했습니다 — 기관에 다시 묻지 않았습니다."
            : `보낸 곳 · ${turn.plan.selected.map((item) => item.institution ?? item.name).join(", ")}`}
        </p>
        {turn.plan.not_selected.length > 0 && (
          <p className="mt-1 text-xs text-neutral-500">
            보내지 않은 곳 · {turn.plan.not_selected.map((item) => item.institution ?? item.name).join(", ")}
          </p>
        )}
        <p className="mt-1 text-xs text-neutral-500">{turn.plan.reason}</p>
      </div>

      {turn.responses.length > 0 && (
        <div
          className={`grid gap-3 ${turn.responses.length > 1 ? "md:grid-cols-2" : ""}`}
        >
          {turn.responses.map((response) => (
            <AdvisorAnswerCard key={response.agent_id} response={response} />
          ))}
        </div>
      )}

      {turn.comparison !== null && (
        <div className="rounded-lg border border-neutral-300 bg-white px-4 py-3">
          <h3 className="text-xs font-medium text-neutral-900">Baton 종합</h3>
          <p className="mt-1 whitespace-pre-line text-sm leading-relaxed text-neutral-700">
            {turn.comparison}
          </p>
          {/* 종합의 출처를 밝힌다 — 허브는 상품 데이터를 갖고 있지 않다 */}
          <p className="mt-2 text-[11px] text-neutral-400">
            각 금융사 AI 가 반환한 결과만 근거로 정리했습니다.
          </p>
        </div>
      )}
    </section>
  );
}
