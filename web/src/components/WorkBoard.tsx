import { readNumber, readString } from "@/lib/detail";
import { remainingLabel } from "@/lib/due-date";
import { agentName } from "@/lib/event-labels";
import type { Work, WorkKind } from "@/types/api";

const GROUPS: Array<{ kind: WorkKind; label: string }> = [
  { kind: "diagnosis", label: "진단" },
  { kind: "delegation", label: "위임" },
  { kind: "deadline", label: "시한" },
  { kind: "police_report", label: "경찰 신고" },
];

export default function WorkBoard({ works }: { works: Work[] }) {
  return (
    <section aria-labelledby="work-board-title" className="space-y-4">
      <h2 id="work-board-title" className="text-sm font-medium text-neutral-400">Work 보드</h2>
      {GROUPS.map(({ kind, label }) => {
        const items = works.filter((item) => item.kind === kind);
        if (items.length === 0) return null;
        return (
          <section key={kind} aria-label={label} className="space-y-2">
            <h3 className="text-xs font-medium text-neutral-500">{label}</h3>
            {items.map((item) => {
              const wave = readNumber(item.detail, "wave");
              const receiptNumber = readString(item.detail, "receipt_number");
              const code = readString(item.detail, "code");
              const message = readString(item.detail, "message");
              const legalBasis = readString(item.detail, "legal_basis");
              const attachment = readString(item.detail, "required_attachment");
              // 추가 확인 대기는 사용자의 판단을 기다리는 상태라 포인트 색으로 구분한다
              const awaitingInput = item.status === "awaiting_input";
              return (
                <article key={item.id} id={`work-${item.id}`} tabIndex={-1} className={`rounded-lg border bg-[#141414] p-6 ${item.kind === "deadline" ? "border-red-900/70" : awaitingInput ? "border-blue-900/70" : "border-neutral-800"}`}>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="text-sm font-medium text-white">{item.title}</p>
                      {item.agent_id && <p className="mt-1 text-xs text-neutral-400">{agentName(item.agent_id)}</p>}
                    </div>
                    <span className={`text-xs ${awaitingInput ? "text-blue-400" : "text-neutral-300"}`}>{item.status_label}</span>
                  </div>
                  {(wave !== null || receiptNumber) && <p className="mt-3 text-xs text-neutral-400">
                    {wave !== null && <span>웨이브 {wave}</span>}
                    {wave !== null && receiptNumber && <span aria-hidden="true"> · </span>}
                    {receiptNumber && <span>{receiptNumber}</span>}
                  </p>}
                  {item.kind === "deadline" && item.due_at && <div className="mt-3 space-y-1 text-xs text-neutral-300">
                    <p><time dateTime={item.due_at}>{item.due_at}</time> <span className="ml-2 font-semibold tabular-nums text-red-400">{remainingLabel(item.due_at)}</span></p>
                    {legalBasis && <p>법적 근거: <span>{legalBasis}</span></p>}
                    {attachment && <p>필수 첨부: <span>{attachment}</span></p>}
                    {item.detail.holidays_considered === false && <p className="text-neutral-400">공휴일은 반영하지 않은 근사치</p>}
                  </div>}
                  {item.status === "failed" && (code || message) && <div className="mt-3 space-y-1 text-xs text-red-400">
                    {code && <p>{code}</p>}
                    {message && <p>{message}</p>}
                  </div>}
                </article>
              );
            })}
          </section>
        );
      })}
    </section>
  );
}
