import { describe, expect, it } from "vitest";

import { ApiError } from "./api";
import { brainError } from "./brain-error";

const labels = { unavailable: "질문 기능만 꺼져 있습니다", fallback: "질문에 답하지 못했습니다" };

describe("brain 호출 실패 해석", () => {
  it("503 brain_unavailable은 해당 기능만 꺼졌다고 알린다", () => {
    const result = brainError(new ApiError(503, "brain_unavailable", "키 없음"), labels);

    expect(result).toEqual({ message: labels.unavailable, exhausted: false });
  });

  it("429는 한도 소진으로 보고 잔여 호출을 0으로 내린다", () => {
    const result = brainError(new ApiError(429, "llm_limit_reached", "한도 초과"), labels);

    expect(result.exhausted).toBe(true);
    expect(result.message).toBe("LLM 호출 한도를 모두 사용했습니다.");
  });

  it("그 밖의 API 오류는 서버가 준 reason을 그대로 쓴다", () => {
    expect(brainError(new ApiError(400, "empty_question", "질문을 입력해야 한다"), labels))
      .toEqual({ message: "질문을 입력해야 한다", exhausted: false });
    expect(brainError(new Error("network"), labels))
      .toEqual({ message: labels.fallback, exhausted: false });
  });
});
