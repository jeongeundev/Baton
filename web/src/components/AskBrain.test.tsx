import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, askBrain } from "@/lib/api";

import AskBrain from "./AskBrain";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, askBrain: vi.fn() };
});

describe("허브 질문", () => {
  beforeEach(() => {
    vi.mocked(askBrain).mockReset().mockResolvedValue({ answer: "현재 접수 상태입니다.", llm_calls_remaining: 5 });
  });

  it("빈 질문은 보내지 않는다", () => {
    render(<AskBrain sessionId="session-1" remaining={8} onRemainingChange={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "질문 보내기" }));
    expect(askBrain).not.toHaveBeenCalled();
  });

  it("답변을 텍스트로 쌓고 남은 호출 수를 갱신한다", async () => {
    const onRemainingChange = vi.fn();
    render(<AskBrain sessionId="session-1" remaining={8} onRemainingChange={onRemainingChange} />);

    fireEvent.change(screen.getByRole("textbox", { name: "허브에 질문" }), { target: { value: "무엇이 남았나요?" } });
    fireEvent.click(screen.getByRole("button", { name: "질문 보내기" }));

    expect(await screen.findByText(/현재 접수 상태입니다/)).toBeVisible();
    expect(askBrain).toHaveBeenCalledWith("session-1", "무엇이 남았나요?");
    await waitFor(() => expect(onRemainingChange).toHaveBeenCalledWith(5));
  });

  it("brain이 불가해도 질문 영역에만 안내한다", async () => {
    vi.mocked(askBrain).mockRejectedValue(new ApiError(503, "brain_unavailable", "키 없음"));
    render(<AskBrain sessionId="session-1" remaining={8} onRemainingChange={vi.fn()} />);

    fireEvent.change(screen.getByRole("textbox", { name: "허브에 질문" }), { target: { value: "상태를 알려줘" } });
    fireEvent.click(screen.getByRole("button", { name: "질문 보내기" }));

    expect(await screen.findByText("API 키가 없어 질문 기능만 꺼져 있습니다. 나머지 대응 화면은 정상적으로 사용할 수 있습니다.")).toBeVisible();
  });

  it("호출 한도가 소진되면 입력을 비활성화한다", () => {
    render(<AskBrain sessionId="session-1" remaining={0} onRemainingChange={vi.fn()} />);

    expect(screen.getByRole("textbox", { name: "허브에 질문" })).toBeDisabled();
    expect(screen.getByText("LLM 호출 한도를 모두 사용했습니다.")).toBeVisible();
  });
});
