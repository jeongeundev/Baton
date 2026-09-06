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

const CONNECT_LABEL = "연결하고 Workspace 만들기";

function started(sessionId: string) {
  return {
    session_id: sessionId,
    profile: {} as never,
    demo_notice: "데모 서비스 — 실제 피해 시 112·1332",
  };
}

describe("마이데이터 연결", () => {
  beforeEach(() => {
    localStorage.clear();
    push.mockReset();
    vi.mocked(startSession).mockReset();
  });

  // 버튼 하나로 남의 금융정보가 나타나면 그것이 어디서 왔는지 알 수 없다 — 가져오기 전에
  // 무엇을 어떤 목적으로 가져오는지 밝힌다
  it("가져올 항목과 목적을 연결 전에 밝힌다", () => {
    render(<Page />);

    const collected = screen.getByRole("region", { name: "조회 항목" });
    expect(collected).toHaveTextContent("계좌 목록");
    expect(collected).toHaveTextContent("거래내역");
    expect(collected).toHaveTextContent("계좌주 정보");
    expect(collected).toHaveTextContent("자동이체·이상거래 진단의 근거");
  });

  it("실제 계좌를 연결하지 않는다는 것을 밝힌다", () => {
    render(<Page />);

    expect(screen.getByText(/실제 계좌를 연결하지 않습니다/)).toBeVisible();
  });

  // 세션은 여기서 처음 만들어진다 — 첫 화면은 아무것도 만들지 않는다
  it("연결하면 세션을 만들고 진단 화면으로 보낸다", async () => {
    vi.mocked(startSession).mockResolvedValue(started("session-1"));
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: CONNECT_LABEL }));

    await waitFor(() => expect(startSession).toHaveBeenCalledOnce());
    expect(localStorage.getItem("baton.session_id")).toBe("session-1");
    expect(push).toHaveBeenCalledWith("/session/session-1/diagnosis");
  });

  it("연결하지 않고 돌아갈 수 있다", () => {
    render(<Page />);

    expect(screen.getByRole("link", { name: "돌아가기" })).toHaveAttribute("href", "/");
  });

  it("실패 사유를 표시하고 다시 시도할 수 있게 한다", async () => {
    vi.mocked(startSession).mockRejectedValue(
      new ApiError(400, "mydata_error", "마이데이터 연결에 실패했습니다"),
    );
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: CONNECT_LABEL }));

    expect(await screen.findByRole("alert")).toHaveTextContent("마이데이터 연결에 실패했습니다");
    expect(screen.getByRole("button", { name: CONNECT_LABEL })).toBeEnabled();
  });
});
