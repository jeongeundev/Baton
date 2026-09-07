import { fieldLabels } from "@/lib/consult-labels";
import type { AdvisorAnswer, ConsultResponse } from "@/types/api";

// 상담 AI 한 곳의 응답. 추천만 보여주면 "챗봇 창 하나"와 다를 게 없으므로, 이 AI 가 무엇을
// 받았고 무엇이 막혔으며 어느 범위를 검토했는지를 답과 같은 카드 안에 둔다.
export default function AdvisorAnswerCard({ response }: { response: ConsultResponse }) {
  const answer = response.status === "ok" ? (response.data as AdvisorAnswer) : null;

  return (
    <article
      aria-label={`${response.name} 응답`}
      className="flex h-full flex-col rounded-lg border border-neutral-200 bg-white"
    >
      <header className="border-b border-neutral-200 px-4 py-3">
        <div className="flex items-baseline justify-between gap-3">
          <h4 className="text-sm font-medium text-neutral-900">{response.name}</h4>
          <span className="shrink-0 text-xs text-neutral-500">
            {(response.elapsed_ms / 1000).toFixed(1)}초
          </span>
        </div>
        {answer && (
          <p className="mt-1 text-xs text-neutral-500">
            {answer.institution} {answer.domain} 상품 {answer.catalog_size}건을 검토해{" "}
            {answer.recommendations.length}건 추천
          </p>
        )}
      </header>

      <dl className="border-b border-neutral-100 bg-neutral-50 px-4 py-2 text-xs text-neutral-600">
        <div className="flex gap-2">
          <dt className="shrink-0 text-neutral-500">전달</dt>
          <dd>{fieldLabels(response.sent_fields)}</dd>
        </div>
        {response.blocked_fields.length > 0 && (
          <div className="mt-1 flex gap-2">
            <dt className="shrink-0 text-neutral-500">차단</dt>
            {/* 이 기관이 받겠다고 선언하지 않은 조건은 나가지 않는다 */}
            <dd className="text-amber-700">
              {fieldLabels(response.blocked_fields)} — 이 기관이 받는 항목이 아닙니다
            </dd>
          </div>
        )}
      </dl>

      <div className="flex-1 space-y-3 p-4">
        {answer === null ? (
          <p className="text-sm text-red-700">{response.error ?? "응답을 받지 못했습니다."}</p>
        ) : answer.matched ? (
          answer.recommendations.map((product) => (
            <section key={product.product_id} className="rounded-md border border-neutral-200 p-3">
              <div className="flex items-baseline justify-between gap-2">
                <h5 className="text-sm font-medium text-neutral-900">{product.name}</h5>
                {/* 핵심 수치는 영역마다 다르다 — 기관이 정한 한 줄을 그대로 쓴다 */}
                <span className="shrink-0 text-xs text-neutral-600">{product.headline}</span>
              </div>
              <ul className="mt-2 space-y-1 text-xs text-neutral-600">
                {product.highlights.map((item) => (
                  <li key={item}>· {item}</li>
                ))}
              </ul>
              <p className="mt-2 text-xs leading-relaxed text-neutral-700">{product.match_reason}</p>
              <p className="mt-2 text-[11px] text-neutral-400">
                {answer.institution} 상품코드 {product.product_id}
              </p>
            </section>
          ))
        ) : (
          <p className="text-sm leading-relaxed text-neutral-700">{answer.no_match_reason}</p>
        )}
        {answer && answer.advice && (
          <p className="text-xs leading-relaxed text-neutral-500">{answer.advice}</p>
        )}
      </div>
    </article>
  );
}
