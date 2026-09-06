import type { DiagnosedCard } from "@/types/api";

// Agent 를 고르기 전에 보는 것 — 진단의 상세 근거(신호·기준선·항목)는 stage 2 의 협업 카드
// 안 DiagnosisCard 가 그대로 갖는다. 여기서는 무엇이 걸렸는지만 말한다.
export default function DiagnosisSummary({ cards }: { cards: DiagnosedCard[] }) {
  const found = cards.filter((item) => item.card.actionable);

  return (
    <section aria-label="금융상황 진단" className="rounded-lg border border-neutral-200 bg-white p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-medium text-neutral-900">내 금융상황 진단</h2>
        <p className="text-xs text-neutral-500">
          {found.length > 0 ? `확인된 건 ${found.length}개` : "확인된 건 없음"}
        </p>
      </div>

      {found.length === 0 ? (
        <p className="mt-3 text-sm text-neutral-600">
          지금 이 계좌에서 처리할 건이 없습니다.
        </p>
      ) : (
        <ul className="mt-4 space-y-4">
          {found.map(({ card }) => (
            <li key={card.workflow_id} className="border-l-2 border-neutral-300 pl-3">
              <p className="text-sm font-medium text-neutral-800">{card.title}</p>
              <p className="mt-1 text-sm leading-relaxed text-neutral-600">{card.summary}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
