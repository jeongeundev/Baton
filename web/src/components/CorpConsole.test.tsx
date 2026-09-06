import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import networkFixture from "@/fixtures/network.json";
import { ApiError, getNetwork, getSession, getStats, listAgents, listRequests, startSession } from "@/lib/api";
import type { Network } from "@/types/api";

import CorpConsole from "./CorpConsole";

const network = networkFixture as unknown as Network;

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    getNetwork: vi.fn(),
    getSession: vi.fn(),
    getStats: vi.fn(),
    listAgents: vi.fn(),
    listRequests: vi.fn(),
    startSession: vi.fn(),
  };
});
const eventFeed = vi.hoisted(() => ({ events: [], connected: false }));
vi.mock("@/lib/useEvents", () => ({ useEvents: () => eventFeed }));

describe("CorpConsole", () => {
  beforeEach(() => {
    window.localStorage.clear();
    vi.clearAllMocks();
    vi.mocked(listRequests).mockResolvedValue([]);
    vi.mocked(getNetwork).mockResolvedValue(network);
    vi.mocked(getStats).mockResolvedValue({ agent_id: "bank-a", total: 0, by_status: {} });
    eventFeed.connected = false;
  });

  it("세션 ID가 없으면 콘솔을 여기서 바로 열 수 있게 한다", () => {
    render(<CorpConsole />);

    expect(screen.getByRole("button", { name: "콘솔 열기" })).toBeVisible();
    expect(startSession).not.toHaveBeenCalled();
  });

  // 기관은 콘솔에 접속하는 순간 "우리가 채울 자리가 있는가"를 봐야 한다 — 세션을 만들기
  // 전에도 네트워크는 읽을 수 있으므로 등록 현황을 먼저 보여준다.
  it("세션을 열기 전에도 등록 현황과 빈 능력을 보여준다", async () => {
    render(<CorpConsole />);

    expect(await screen.findByRole("article", { name: "은행A (주거래·송금 은행)" })).toBeVisible();
    expect(screen.getByText(/아직 아무 기관도 맡지 않은 능력/)).toBeVisible();
    expect(screen.getByRole("article", { name: "보이스피싱 긴급 대응" })).toBeVisible();
    await waitFor(() => expect(getNetwork).toHaveBeenCalledWith(null));
  });

  it("네트워크를 읽지 못해도 콘솔은 열 수 있다", async () => {
    vi.mocked(getNetwork).mockRejectedValue(new ApiError(503, "upstream", "서버에 연결하지 못했습니다"));
    render(<CorpConsole />);

    expect(await screen.findByRole("alert")).toHaveTextContent("서버에 연결하지 못했습니다");
    expect(screen.getByRole("button", { name: "콘솔 열기" })).toBeEnabled();
  });

  it("세션 ID가 있으면 등록 API 결과로 기관 선택기를 채운다", async () => {
    window.localStorage.setItem("baton.session_id", "session-1");
    vi.mocked(getSession).mockResolvedValue({} as never);
    vi.mocked(listAgents).mockResolvedValue([
      {
        id: "bank-a",
        name: "은행A",
        card_url: "https://bank-a.example/card",
        rpc_url: "https://bank-a.example/rpc",
        skills: [],
        institution: "bank-a",
        registered_at: "2026-08-25T00:00:00Z",
        registered_by: "system",
        owner_session_id: null,
        scope: "global",
      },
    ]);

    render(<CorpConsole />);

    expect(await screen.findByRole("option", { name: "은행A" })).toBeVisible();
    await waitFor(() => expect(listAgents).toHaveBeenCalledWith("session-1"));
  });

  it("저장된 세션이 서버에 없으면 세션 시작 안내로 돌아간다", async () => {
    window.localStorage.setItem("baton.session_id", "expired-session");
    vi.mocked(getSession).mockRejectedValue(new ApiError(404, "not_found", "세션 없음"));

    render(<CorpConsole />);

    expect(await screen.findByRole("button", { name: "콘솔 열기" })).toBeVisible();
    expect(window.localStorage.getItem("baton.session_id")).toBeNull();
  });

  it("탭을 누르면 선택된 탭이 바뀐다", async () => {
    window.localStorage.setItem("baton.session_id", "session-1");
    vi.mocked(getSession).mockResolvedValue({} as never);
    vi.mocked(listAgents).mockResolvedValue([{
      id: "bank-a",
      name: "은행A",
      card_url: "https://bank-a.example/card",
      rpc_url: "https://bank-a.example/rpc",
      skills: [],
      institution: "bank-a",
      registered_at: "2026-08-25T00:00:00Z",
      registered_by: "system",
      owner_session_id: null,
      scope: "global",
    }]);
    vi.mocked(listRequests).mockResolvedValue([]);
    render(<CorpConsole />);

    await screen.findByRole("option", { name: "은행A" });
    const requestsTab = screen.getByRole("tab", { name: "요청함" });
    expect(requestsTab).toBeEnabled();
    fireEvent.click(requestsTab);

    expect(requestsTab).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: "Agent 등록" })).toHaveAttribute("aria-selected", "false");
  });

  it("기관 선택이 바뀌면 셸에서 해당 기관의 요청 목록을 다시 읽는다", async () => {
    window.localStorage.setItem("baton.session_id", "session-1");
    vi.mocked(getSession).mockResolvedValue({} as never);
    vi.mocked(listAgents).mockResolvedValue([
      { id: "bank-a", name: "은행A", card_url: "a", rpc_url: "a", skills: [], institution: "bank-a", registered_at: "2026-08-25T00:00:00Z", registered_by: "system", owner_session_id: null, scope: "global" },
      { id: "bank-b", name: "은행B", card_url: "b", rpc_url: "b", skills: [], institution: "bank-b", registered_at: "2026-08-25T00:00:00Z", registered_by: "system", owner_session_id: null, scope: "global" },
    ]);
    vi.mocked(listRequests).mockResolvedValue([]);

    render(<CorpConsole />);

    const selector = await screen.findByRole("combobox", { name: "기관 선택" });
    await waitFor(() => expect(listRequests).toHaveBeenCalledWith("session-1", "bank-a"));
    fireEvent.change(selector, { target: { value: "bank-b" } });
    await waitFor(() => expect(listRequests).toHaveBeenCalledWith("session-1", "bank-b"));
  });

  it("현황 탭에 선택 기관의 현황을 연결한다", async () => {
    window.localStorage.setItem("baton.session_id", "session-1");
    vi.mocked(getSession).mockResolvedValue({} as never);
    vi.mocked(listAgents).mockResolvedValue([{
      id: "bank-a", name: "은행A", card_url: "a", rpc_url: "a", skills: [], institution: "bank-a",
      registered_at: "2026-08-25T00:00:00Z", registered_by: "system", owner_session_id: null, scope: "global",
    }]);

    render(<CorpConsole />);

    await screen.findByRole("option", { name: "은행A" });
    const statsTab = screen.getByRole("tab", { name: "현황" });
    await waitFor(() => expect(statsTab).toBeEnabled());
    fireEvent.click(statsTab);
    expect(await screen.findByText("이 허브를 통해 접수한 요청")).toBeVisible();
    await waitFor(() => expect(getStats).toHaveBeenCalledWith("session-1", "bank-a"));
  });

  // 등록 직후 안내는 탭을 옮기면 사라진다 — 우리 Agent 가 맡은 자리와 실행 가능해진 업무를
  // 콘솔 안에서 다시 확인할 수 있어야 한다.
  it("현황 탭에서 네트워크 협업 현황을 다시 확인할 수 있다", async () => {
    window.localStorage.setItem("baton.session_id", "session-1");
    vi.mocked(getSession).mockResolvedValue({} as never);
    vi.mocked(listAgents).mockResolvedValue([{
      id: "bank-a", name: "은행A", card_url: "a", rpc_url: "a", skills: [], institution: "bank-a",
      registered_at: "2026-08-25T00:00:00Z", registered_by: "system", owner_session_id: null, scope: "global",
    }]);

    render(<CorpConsole />);

    await screen.findByRole("option", { name: "은행A" });
    fireEvent.click(screen.getByRole("tab", { name: "현황" }));

    const fraud = await screen.findByRole("article", { name: "보이스피싱 긴급 대응" });
    expect(within(fraud).getByText("실행 불가")).toBeVisible();
    await waitFor(() => expect(getNetwork).toHaveBeenCalledWith("session-1"));
  });

  it("이벤트 스트림이 끊기면 헤더에 재연결 상태를 알린다", async () => {
    window.localStorage.setItem("baton.session_id", "session-1");
    vi.mocked(getSession).mockResolvedValue({} as never);
    vi.mocked(listAgents).mockResolvedValue([]);

    render(<CorpConsole />);

    expect(await screen.findByText("연결 끊김 — 재연결 중")).toBeVisible();
  });

  it("이벤트 스트림이 연결되어 있으면 재연결 안내를 띄우지 않는다", async () => {
    window.localStorage.setItem("baton.session_id", "session-1");
    vi.mocked(getSession).mockResolvedValue({} as never);
    vi.mocked(listAgents).mockResolvedValue([]);
    eventFeed.connected = true;

    render(<CorpConsole />);

    await screen.findByRole("tab", { name: "Agent 등록" });
    expect(screen.queryByText("연결 끊김 — 재연결 중")).toBeNull();
  });
});
