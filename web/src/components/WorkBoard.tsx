import { agentName } from "@/lib/event-labels";
import type { Work, WorkKind } from "@/types/api";

const GROUPS: Array<{ kind: WorkKind; label: string }> = [
  { kind: "diagnosis", label: "진단" },
  { kind: "delegation", label: "위임" },
  { kind: "deadline", label: "시한" },
  { kind: "police_report", label: "경찰 신고" },
];

function text(detail: Record<string, unknown>, key: string): string | null {
  const value = detail[key];
  return typeof value === "string" && value ? value : null;
}

function remainingLabel(dueAt: string): string {
  const [year, month, day] = dueAt.split("-").map(Number);
  const today = new Date();
  const due = Date.UTC(year, month - 1, day);
  const current = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  const days = Math.round((due - current) / 86_400_000);
  if (days === 0) return "D-Day";
  return days > 0 ? `D-${days}` : `D+${Math.abs(days)}`;
}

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
              const wave = typeof item.detail.wave === "number" ? item.detail.wave : null;
              const receiptNumber = text(item.detail, "receipt_number");
              const code = text(item.detail, "code");
              const message = text(item.detail, "message");
              const legalBasis = text(item.detail, "legal_basis");
              const attachment = text(item.detail, "required_attachment");
              return (
                <article key={item.id} id={`work-${item.id}`} tabIndex={-1} className={`rounded-lg border bg-[#141414] p-4 ${item.kind === "deadline" ? "border-red-900/70" : "border-neutral-800"}`}>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <p className="text-sm font-medium text-white">{item.title}</p>
                      {item.agent_id && <p className="mt-1 text-xs text-neutral-400">{agentName(item.agent_id)}</p>}
                    </div>
                    <span className="text-xs text-neutral-300">{item.status_label}</span>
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
