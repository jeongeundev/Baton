import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getNetwork, startSession } from "@/lib/api";

import Page from "./page";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getNetwork: vi.fn(), startSession: vi.fn() };
});

const OPEN_LABEL = "금융 AI Workspace 열기";
const RESUME_LABEL = "진행 중인 Workspace 열기";
const CONSOLE_LABEL = "기관 콘솔 열기";

describe("Home", () => {
  beforeEach(() => {
    localStorage.clear();
    push.mockReset();
    vi.mocked(startSession).mockReset();
    vi.mocked(getNetwork).mockReset();
  });

  // 사용자는 둘이다 — 등록된 AI 에게 묻는 소비자와, AI 를 등록해 그 질문을 받는 기관.
  // 첫 화면은 어느 쪽인지만 고르게 하고 둘을 대등하게 둔다.
  it("금융소비자와 금융기관 두 갈래를 대등하게 둔다", () => {
    render(<Page />);

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("BATON");
    const consumer = screen.getByRole("region", { name: "금융소비자" });
    const institution = screen.getByRole("region", { name: "금융기관" });
    expect(within(consumer).getByRole("button", { name: OPEN_LABEL })).toBeInTheDocument();
    expect(within(institution).getByRole("link", { name: CONSOLE_LABEL })).toHaveAttribute(
      "href",
      "/corp",
    );
  });

  it("첫 화면은 서버를 읽지 않는다", () => {
    render(<Page />);

    expect(getNetwork).not.toHaveBeenCalled();
    expect(startSession).not.toHaveBeenCalled();
  });

  // 상담에는 마이데이터가 필요 없다 — 계좌·거래를 받지 않는 세션으로 연다
  it("Workspace 는 프로필 없는 세션으로 열린다", async () => {
    vi.mocked(startSession).mockResolvedValue({
      session_id: "session-1",
      profile: null as never,
      demo_notice: "데모",
    });
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: OPEN_LABEL }));

    await waitFor(() => expect(startSession).toHaveBeenCalledWith(false));
    expect(push).toHaveBeenCalledWith("/workspace/session-1");
    expect(localStorage.getItem("baton.session_id")).toBe("session-1");
  });

  it("진행 중인 Workspace 가 없으면 여는 길도 두지 않는다", () => {
    render(<Page />);

    expect(screen.queryByRole("link", { name: RESUME_LABEL })).toBeNull();
  });

  it("진행 중인 Workspace 가 있으면 이어서 열 수 있다", () => {
    localStorage.setItem("baton.session_id", "session-9");
    render(<Page />);

    expect(screen.getByRole("link", { name: RESUME_LABEL })).toHaveAttribute(
      "href",
      "/workspace/session-9",
    );
  });

  // 실행 위임은 대표 흐름이 아니다 — 있지만 아래로 내려간다
  it("실행 위임 흐름은 별도 진입으로만 둔다", () => {
    render(<Page />);

    expect(screen.getByRole("link", { name: "마이데이터를 연결해" })).toHaveAttribute(
      "href",
      "/connect",
    );
    expect(screen.queryByText(/자동이체/)).toBeNull();
  });
});
