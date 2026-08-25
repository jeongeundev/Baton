export function remainingLabel(dueAt: string): string {
  const [year, month, day] = dueAt.split("-").map(Number);
  const today = new Date();
  const due = Date.UTC(year, month - 1, day);
  const current = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  const days = Math.round((due - current) / 86_400_000);
  if (days === 0) return "D-Day";
  return days > 0 ? `D-${days}` : `D+${Math.abs(days)}`;
}
