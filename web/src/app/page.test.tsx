import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, startSession } from "@/lib/api";

import Page from "./page";

const push = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, startSession: vi.fn() };
});

describe("랜딩 온보딩", () => {
  beforeEach(() => {
    localStorage.clear();
    push.mockReset();
    vi.mocked(startSession).mockReset();
  });

  it("동의 전에는 세션 시작 버튼을 비활성화한다", () => {
    render(<Page />);

    expect(screen.getByRole("button", { name: "동의하고 테스트 계정으로 시작" })).toBeDisabled();
  });

  it("동의 후 세션을 시작하고 해당 세션으로 이동한다", async () => {
    vi.mocked(startSession).mockResolvedValue({
      session_id: "session-1",
      profile: {} as never,
      demo_notice: "데모 서비스 — 실제 피해 시 112·1332",
    });
    render(<Page />);

    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "동의하고 테스트 계정으로 시작" }));

    await waitFor(() => expect(startSession).toHaveBeenCalledOnce());
    expect(localStorage.getItem("baton.session_id")).toBe("session-1");
    expect(push).toHaveBeenCalledWith("/session/session-1");
  });

  it("API 실패 사유를 표시하고 다시 시도할 수 있게 한다", async () => {
    vi.mocked(startSession).mockRejectedValue(
      new ApiError(400, "mydata_error", "마이데이터 연결에 실패했습니다"),
    );
    render(<Page />);

    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "동의하고 테스트 계정으로 시작" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("마이데이터 연결에 실패했습니다");
    expect(screen.getByRole("button", { name: "동의하고 테스트 계정으로 시작" })).toBeEnabled();
  });
});
