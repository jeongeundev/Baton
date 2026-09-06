// 사용자가 고른 Agent 는 협업 후보를 구성하는 화면 상태다 — 실제 실행 범위는 동의 범위가
// 확정하므로 서버에 보내지 않고 세션별로 브라우저에 둔다. 세션이 다르면 등록된 Agent 도
// 다르므로 키를 세션으로 나눈다.
const PREFIX = "baton.agents.";

function key(sessionId: string): string {
  return `${PREFIX}${sessionId}`;
}

export function saveSelection(sessionId: string, agentIds: string[]): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(key(sessionId), JSON.stringify(agentIds));
}

export function loadSelection(sessionId: string): string[] {
  if (typeof window === "undefined") return [];
  const stored = window.localStorage.getItem(key(sessionId));
  if (stored === null) return [];
  try {
    const parsed: unknown = JSON.parse(stored);
    // 남의 손을 탄 값으로 화면이 죽지 않게 한다 — 선택은 다시 하면 그만이다
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === "string") : [];
  } catch {
    return [];
  }
}
