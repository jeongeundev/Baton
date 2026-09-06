import type { DiagnosedCard, DiagnosisCard as DiagnosisCardData, FraudDiagnosisCard } from "@/types/api";

const FRAUD_EMERGENCY = "fraud_emergency";

function formatAmount(amount: number): string {
  return `${amount.toLocaleString("ko-KR")}원`;
}

// 화면은 업무마다 다르게 보여도 된다 — 금지된 것은 허브가 업무를 아는 것이다.
// 사기 진단의 신호·기준선은 그 workflow 의 카드에만 있으므로 여기서만 그린다.
function isFraudCard(card: DiagnosisCardData): card is FraudDiagnosisCard {
  return card.workflow_id === FRAUD_EMERGENCY;
}

export default function DiagnosisCard({ card, work }: DiagnosedCard) {
  return (
    <article className="rounded-lg border border-neutral-200 bg-white p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-2xl">
          <h2 className="text-sm font-medium text-neutral-600">{card.title}</h2>
          <p className="mt-1 text-sm leading-relaxed text-neutral-700">{card.summary}</p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          {isFraudCard(card) && (
            <span
              className={
                card.suspicious
                  ? "rounded-md border border-red-200 bg-red-50 px-2 py-1 text-red-700"
                  : "rounded-md border border-neutral-300 px-2 py-1 text-neutral-700"
              }
            >
              {card.confidence}
            </span>
          )}
          {work && (
            <span className="rounded-md border border-neutral-300 px-2 py-1 text-neutral-700">
              {work.status_label}
            </span>
          )}
        </div>
      </div>

      {isFraudCard(card) && (
        <>
          {card.transaction && (
            <dl className="mt-5 grid gap-4 border-y border-neutral-200 py-4 text-sm sm:grid-cols-4">
              <div>
                <dt className="text-neutral-500">발생 시각</dt>
                <dd className="mt-1 text-neutral-700">{card.transaction.occurred_at}</dd>
              </div>
              <div>
                <dt className="text-neutral-500">금액</dt>
                <dd className="mt-1 font-semibold tabular-nums text-neutral-900">
                  {formatAmount(card.transaction.amount_krw)}
                </dd>
              </div>
              <div>
                <dt className="text-neutral-500">채널</dt>
                <dd className="mt-1 text-neutral-700">{card.transaction.channel}</dd>
              </div>
              <div>
                <dt className="text-neutral-500">상대</dt>
                <dd className="mt-1 text-neutral-700">{card.transaction.counterparty_masked}</dd>
              </div>
            </dl>
          )}

          {card.signals.length > 0 && (
            <section className="mt-5">
              <h3 className="text-sm font-medium text-neutral-600">감지 신호</h3>
              <ul className="mt-2 space-y-2 text-sm text-neutral-700">
                {card.signals.map((signal) => (
                  <li key={signal.id} className="flex gap-2">
                    <span aria-hidden="true" className="text-red-600">•</span>
                    {signal.label}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="mt-5">
            <h3 className="text-sm font-medium text-neutral-600">평소 패턴 근거</h3>
            <dl className="mt-2 grid gap-3 text-sm sm:grid-cols-4">
              <div>
                <dt className="text-neutral-500">최대 출금</dt>
                <dd className="mt-1 tabular-nums text-neutral-700">
                  {formatAmount(card.baseline.withdrawal_max_krw)}
                </dd>
              </div>
              <div>
                <dt className="text-neutral-500">중앙값</dt>
                <dd className="mt-1 tabular-nums text-neutral-700">
                  {formatAmount(card.baseline.withdrawal_median_krw)}
                </dd>
              </div>
              <div>
                <dt className="text-neutral-500">검토한 출금</dt>
                <dd className="mt-1 text-neutral-700">{card.baseline.reviewed_count}건</dd>
              </div>
              <div>
                <dt className="text-neutral-500">조회 기간</dt>
                <dd className="mt-1 tabular-nums text-neutral-700">
                  {card.baseline.period.from_date}–{card.baseline.period.to_date}
                </dd>
              </div>
            </dl>
          </section>
        </>
      )}
    </article>
  );
}
