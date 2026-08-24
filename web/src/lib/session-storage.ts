const SESSION_ID_KEY = "baton.session_id";

export function saveSessionId(sessionId: string): void {
  if (typeof window !== "undefined") {
    window.localStorage.setItem(SESSION_ID_KEY, sessionId);
  }
}

export function loadSessionId(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  return window.localStorage.getItem(SESSION_ID_KEY);
}

export function clearSessionId(): void {
  if (typeof window !== "undefined") {
    window.localStorage.removeItem(SESSION_ID_KEY);
  }
}
