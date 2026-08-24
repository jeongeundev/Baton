import type { InboxItem } from "@/types/api";

function remainingLabel(dueAt: string): string {
  const [year, month, day] = dueAt.split("-").map(Number);
  const today = new Date();
  const days = Math.round((Date.UTC(year, month - 1, day) - Date.UTC(
    today.getFullYear(), today.getMonth(), today.getDate(),
  )) / 86_400_000);
  if (days === 0) return "D-Day";
  return days > 0 ? `D-${days}` : `D+${Math.abs(days)}`;
}

function focusTarget(id: string) {
  const target = document.getElementById(id);
  target?.scrollIntoView({ behavior: "smooth", block: "center" });
  target?.focus({ preventScroll: true });
}

export default function Inbox({
  items,
  onOpenPoliceReport,
}: {
  items: InboxItem[];
  onOpenPoliceReport: (workId: string) => void;
}) {
  const open = (item: InboxItem) => {
    if (item.type === "police_report" && item.work_id) {
      onOpenPoliceReport(item.work_id);
      queueMicrotask(() => focusTarget(`police-report-${item.work_id}`));
      return;
    }
    if (item.type === "consent") focusTarget("consent-card");
    else if (item.type === "mandate") focusTarget("mandate-card");
    else if (item.work_id) focusTarget(`work-${item.work_id}`);
  };

  return (
    <section aria-labelledby="inbox-title" className="border-b border-neutral-800 pb-4">
      <div className="flex flex-wrap items-center gap-3">
        <h2 id="inbox-title" className="text-sm font-medium text-white">인박스</h2>
        {items.length === 0 ? <p className="text-sm text-neutral-500">지금 필요한 판단이 없다</p> : items.map((item, index) => (
          <button
            key={`${item.type}-${item.work_id ?? index}`}
            type="button"
            onClick={() => open(item)}
            className="rounded-lg border border-neutral-800 bg-[#141414] px-3 py-2 text-left text-xs text-neutral-300 hover:border-neutral-700"
          >
            {item.title}
            {item.type === "deadline" && item.due_at && <span className="ml-2 tabular-nums text-red-400">{item.due_at} · {remainingLabel(item.due_at)}</span>}
          </button>
        ))}
      </div>
    </section>
  );
}
