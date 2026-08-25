import { ApiError } from "./api";

type Labels = { unavailable: string; fallback: string };

// brain 경로만 503 이 되고 나머지 화면은 계속 도는 서버 설계를 화면 문구로 옮긴다 (ADR-003)
export function brainError(caught: unknown, labels: Labels): { message: string; exhausted: boolean } {
  if (caught instanceof ApiError && caught.status === 503 && caught.code === "brain_unavailable") {
    return { message: labels.unavailable, exhausted: false };
  }
  if (caught instanceof ApiError && caught.status === 429) {
    return { message: "LLM 호출 한도를 모두 사용했습니다.", exhausted: true };
  }
  return { message: caught instanceof ApiError ? caught.reason : labels.fallback, exhausted: false };
}
