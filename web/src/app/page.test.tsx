import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import networkFixture from "@/fixtures/network.json";
import { ApiError, getNetwork, startSession } from "@/lib/api";
import type { Network } from "@/types/api";

import Page from "./page";

const push = vi.fn();
const network = networkFixture as unknown as Network;

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getNetwork: vi.fn(), startSession: vi.fn() };
});

const START_LABEL = "데모 프로필로 Workspace 열기";
const REGISTER_LABEL = "기관으로 Agent 등록하기";

describe("랜딩", () => {
  beforeEach(() => {
    localStorage.clear();
    push.mockReset();
    vi.mocked(startSession).mockReset();
    vi.mocked(getNetwork).mockReset().mockResolvedValue(network);
  });

  it("세션 없이 네트워크를 먼저 보여준다", async () => {
    render(<Page />);

    expect(await screen.findByRole("article", { name: "자동이체 출금계좌 이동" })).toBeInTheDocument();
    expect(vi.mocked(getNetwork)).toHaveBeenCalledWith(null);
  });

  it("누르기 전에 무엇이 들어오는지와 합성 데이터임을 알린다", () => {
    render(<Page />);

    // 실제 마이데이터 연동으로 읽히면 안 된다 — 데모 진입이라는 사실을 화면이 말한다
    expect(screen.getByText(/실제 계좌를 연결하지 않으며/)).toBeInTheDocument();
    expect(screen.getByText(/은행A · 계좌 2개 · 최근 거래 26건/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: START_LABEL })).toBeEnabled();
  });

  it("누르면 세션을 시작하고 해당 세션으로 이동한다", async () => {
    vi.mocked(startSession).mockResolvedValue({
      session_id: "session-1",
      profile: {} as never,
      demo_notice: "데모 서비스 — 실제 피해 시 112·1332",
    });
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: START_LABEL }));

    await waitFor(() => expect(startSession).toHaveBeenCalledOnce());
    expect(localStorage.getItem("baton.session_id")).toBe("session-1");
    expect(push).toHaveBeenCalledWith("/session/session-1");
  });

  it("API 실패 사유를 표시하고 다시 시도할 수 있게 한다", async () => {
    vi.mocked(startSession).mockRejectedValue(
      new ApiError(400, "mydata_error", "마이데이터 연결에 실패했습니다"),
    );
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: START_LABEL }));

    expect(await screen.findByRole("alert")).toHaveTextContent("마이데이터 연결에 실패했습니다");
    expect(screen.getByRole("button", { name: START_LABEL })).toBeEnabled();
  });

  // 콘솔에서 먼저 등록하고 오면 그 등록은 그 세션 소유다 — 여기서 세션을 새로 만들면 등록이 사라진다
  it("세션이 이미 있으면 새로 만들지 않고 그 세션으로 들어간다", async () => {
    localStorage.setItem("baton.session_id", "session-9");
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: START_LABEL }));

    await waitFor(() => expect(push).toHaveBeenCalledWith("/session/session-9"));
    expect(startSession).not.toHaveBeenCalled();
  });

  it("등록하러 갈 때도 같은 세션을 쓴다", async () => {
    localStorage.setItem("baton.session_id", "session-9");
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: REGISTER_LABEL }));

    await waitFor(() => expect(push).toHaveBeenCalledWith("/corp"));
    expect(startSession).not.toHaveBeenCalled();
  });

  it("세션이 없으면 등록하러 갈 때 세션을 만들어 준다", async () => {
    vi.mocked(startSession).mockResolvedValue({
      session_id: "session-2",
      profile: {} as never,
      demo_notice: "데모 서비스 — 실제 피해 시 112·1332",
    });
    render(<Page />);

    fireEvent.click(screen.getByRole("button", { name: REGISTER_LABEL }));

    await waitFor(() => expect(push).toHaveBeenCalledWith("/corp"));
    expect(localStorage.getItem("baton.session_id")).toBe("session-2");
  });

  it("세션이 있으면 그 세션이 등록한 기관까지 포함해 네트워크를 읽는다", async () => {
    localStorage.setItem("baton.session_id", "session-9");
    render(<Page />);

    await waitFor(() => expect(vi.mocked(getNetwork)).toHaveBeenCalledWith("session-9"));
    expect(screen.getByRole("link", { name: "진행 중인 Workspace 열기" })).toHaveAttribute(
      "href",
      "/session/session-9",
    );
  });
});
