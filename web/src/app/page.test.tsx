import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, getNetwork, startSession } from "@/lib/api";

import Page from "./page";

const push = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getNetwork: vi.fn(), startSession: vi.fn() };
});

const CREATE_LABEL = "Workspace 만들기";
const OPEN_LABEL = "진행 중인 Workspace 열기";

function started(sessionId: string) {
  return {
    session_id: sessionId,
    profile: {} as never,
    demo_notice: "데모 서비스 — 실제 피해 시 112·1332",
  };
}

describe("Home", () => {
  beforeEach(() => {
    localStorage.clear();
    push.mockReset();
    vi.mocked(startSession).mockReset();
    vi.mocked(getNetwork).mockReset();
  });

  it("한 문장과 Workspace 를 만드는 동작을 둔다", () => {
    render(<Page />);

    expect(screen.getByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: CREATE_LABEL })).toBeEnabled();
  });

  // Home 은 다른 화면의 내용을 요약하지 않는다 — 네트워크를 읽을 이유 자체가 없다
  it("네트워크를 읽지 않는다", async () => {
    render(<Page />);

    await waitFor(() => expect(screen.getByRole("button", { name: CREATE_LABEL })).toBeEnabled());
    expect(getNetwork).not.toHaveBeenCalled();
  });

  it("Agent·능력·협업·합성 데이터 안내는 본문에 두지 않는다", () => {
    render(<Page />);

    expect(screen.queryByText(/등록된 Agent/)).toBeNull();
    expect(screen.queryByText(/빈 역할/)).toBeNull();
    expect(screen.queryByText(/자동이체/)).toBeNull();
    expect(screen.queryByText(/합성 데이터/)).toBeNull();
  });

  it("보조 진입은 디렉토리와 기관 콘솔 둘뿐이다", () => {
    render(<Page />);

    expect(screen.getByRole("link", { name: "Agent 디렉토리 보기 →" })).toHaveAttribute(
      "href",
      "/directory",
    );
    expect(screen.getByRole("link", { name: "기관 콘솔 →" })).toHaveAttribute("href", "/corp");
    expect(screen.getAllByRole("link")).toHaveLength(2);
  });

  it("진행 중인 Workspace 가 없으면 여는 길도 두지 않는다", () => {
    render(<Page />);

    expect(screen.queryByRole("link", { name: OPEN_LABEL })).toBeNull();
  });

  it("진행 중인 Workspace 가 있으면 만들기 옆에서 이어갈 수 있다", () => {
    localStorage.setItem("baton.session_id", "session-9");
    render(<Page />);

    expect(screen.getByRole("link", { name: OPEN_LABEL })).toHaveAttribute(
      "href",
      "/session/session-9",
    );
    expect(screen.getByRole("button", { name: CREATE_LABEL })).toBeEnabled();
  });

  it("만들면 새 세션을 열고 그 Workspace 로 이동한다", async () => {
    vi.mocked(startSession).mockResolvedValue(started("session-1"));
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: CREATE_LABEL }));

    await waitFor(() => expect(startSession).toHaveBeenCalledOnce());
    expect(localStorage.getItem("baton.session_id")).toBe("session-1");
    expect(push).toHaveBeenCalledWith("/session/session-1");
  });

  // 이어가기는 옆의 링크가 맡는다 — "만들기"가 기존 세션으로 보내면 라벨이 거짓말이 된다
  it("진행 중인 Workspace 가 있어도 만들기는 새로 만든다", async () => {
    localStorage.setItem("baton.session_id", "session-9");
    vi.mocked(startSession).mockResolvedValue(started("session-10"));
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: CREATE_LABEL }));

    await waitFor(() => expect(push).toHaveBeenCalledWith("/session/session-10"));
    expect(localStorage.getItem("baton.session_id")).toBe("session-10");
  });

  it("API 실패 사유를 표시하고 다시 시도할 수 있게 한다", async () => {
    vi.mocked(startSession).mockRejectedValue(
      new ApiError(400, "mydata_error", "마이데이터 연결에 실패했습니다"),
    );
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: CREATE_LABEL }));

    expect(await screen.findByRole("alert")).toHaveTextContent("마이데이터 연결에 실패했습니다");
    expect(screen.getByRole("button", { name: CREATE_LABEL })).toBeEnabled();
  });
});
