import { remainingLabel } from "@/lib/due-date";
import type { InboxItem } from "@/types/api";

function focusTarget(id: string) {
  const target = document.getElementById(id);
  target?.scrollIntoView({ behavior: "smooth", block: "center" });
  target?.focus({ preventScroll: true });
}

export default function Inbox({
  items,
  onOpenPoliceReport,
  onOpenInputRequest,
}: {
  items: InboxItem[];
  onOpenPoliceReport: (workId: string) => void;
  onOpenInputRequest: (workId: string) => void;
}) {
  const open = (item: InboxItem) => {
    if (item.type === "police_report") {
      onOpenPoliceReport(item.work_id);
      queueMicrotask(() => focusTarget(`police-report-${item.work_id}`));
      return;
    }
    if (item.type === "input_required") {
      onOpenInputRequest(item.work_id);
      queueMicrotask(() => focusTarget(`input-request-${item.work_id}`));
      return;
    }
    if (item.type === "consent") focusTarget("consent-card");
    else if (item.type === "mandate") focusTarget("mandate-card");
    else focusTarget(`work-${item.work_id}`);
  };

  return (
    <section aria-labelledby="inbox-title" className="border-b border-neutral-800 pb-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="inbox-title" className="text-sm font-medium text-white">인박스</h2>
        {items.length === 0 ? <p className="text-sm text-neutral-500">지금 필요한 판단이 없다</p> : items.map((item, index) => (
          <button
            key={`${item.type}-${"work_id" in item ? item.work_id : index}`}
            type="button"
            onClick={() => open(item)}
            className={`rounded-lg border bg-[#141414] px-3 py-2 text-left text-xs text-neutral-300 hover:border-neutral-700 ${item.type === "input_required" ? "border-blue-900/70" : "border-neutral-800"}`}
          >
            {item.type === "input_required" && <span className="mr-2 text-blue-400">추가 확인 요청</span>}
            {item.title}
            {item.type === "deadline" && item.due_at && <span className="ml-2 tabular-nums text-red-400">{item.due_at} · {remainingLabel(item.due_at)}</span>}
          </button>
        ))}
      </div>
    </section>
  );
}
