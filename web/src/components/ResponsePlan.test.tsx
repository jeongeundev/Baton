import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, getResponsePlan } from "@/lib/api";

import ResponsePlan from "./ResponsePlan";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getResponsePlan: vi.fn() };
});

describe("대응 플랜", () => {
  beforeEach(() => {
    vi.mocked(getResponsePlan).mockReset().mockResolvedValue({
      plan: "완료 항목\n은행A 피해구제 접수\n남은 항목\n서면 신청서류 제출",
      llm_calls_remaining: 6,
    });
  });

  it("버튼을 누를 때만 플랜을 불러오고 남은 호출 수를 반영한다", async () => {
    const onRemainingChange = vi.fn();
    render(<ResponsePlan sessionId="session-1" remaining={8} onRemainingChange={onRemainingChange} />);

    expect(getResponsePlan).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "대응 플랜 보기" }));

    expect(await screen.findByText("은행A 피해구제 접수")).toBeVisible();
    expect(screen.getByText("남은 LLM 호출 6회")).toBeVisible();
    expect(getResponsePlan).toHaveBeenCalledWith("session-1");
    await waitFor(() => expect(onRemainingChange).toHaveBeenCalledWith(6));
  });

  it("호출 한도 응답은 잔여 수를 0으로 갱신한다", async () => {
    const onRemainingChange = vi.fn();
    vi.mocked(getResponsePlan).mockRejectedValue(new ApiError(429, "llm_limit_exceeded", "한도 소진"));
    render(<ResponsePlan sessionId="session-1" remaining={1} onRemainingChange={onRemainingChange} />);

    fireEvent.click(screen.getByRole("button", { name: "대응 플랜 보기" }));

    expect(await screen.findByText("LLM 호출 한도를 모두 사용했습니다.")).toBeVisible();
    expect(onRemainingChange).toHaveBeenCalledWith(0);
  });

  it("잔여 호출이 0이면 플랜 요청을 비활성화한다", () => {
    render(<ResponsePlan sessionId="session-1" remaining={0} onRemainingChange={vi.fn()} />);

    expect(screen.getByRole("button", { name: "대응 플랜 보기" })).toBeDisabled();
  });
});
