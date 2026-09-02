// 감사 이벤트와 Work 의 detail 은 서버가 자유 형태로 채우는 Record 다 — 읽는 쪽에서 형을 확인한다
export function readString(detail: Record<string, unknown>, key: string): string | null {
  const value = detail[key];
  return typeof value === "string" && value ? value : null;
}

export function readNumber(detail: Record<string, unknown>, key: string): number | null {
  const value = detail[key];
  return typeof value === "number" ? value : null;
}

export function readStrings(detail: Record<string, unknown>, key: string): string[] {
  const value = detail[key];
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}
