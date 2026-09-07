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
const DELEGATION_LABEL = "마이데이터 연결하고 시작";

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

  // 비협상 규칙 — 상담 진입은 목록이 아니라 목적이다. 옛 문구("고른 금융사 AI 들이")는
  // 사용자가 회사를 먼저 고르는 것처럼 읽혀 이 규칙을 첫 화면에서 뒤집고 있었다.
  it("금융사를 고르는 것이 아니라는 사실을 소비자 카드가 말한다", () => {
    render(<Page />);

    const consumer = screen.getByRole("region", { name: "금융소비자" });
    expect(within(consumer).getByText(/물어봐야 할지 고민하지 않아도/)).toBeVisible();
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

  // 실행 위임은 대표 흐름이 아니다 — 두 갈래 아래에 따로 두되, 심사자가 지나치지 않도록
  // 문장 속 링크가 아니라 제 영역을 갖는다
  it("실행 위임 흐름은 별도 진입으로만 둔다", () => {
    render(<Page />);

    const delegation = screen.getByRole("region", { name: "실행형 Agent 위임" });
    expect(within(delegation).getByRole("link", { name: DELEGATION_LABEL })).toHaveAttribute(
      "href",
      "/connect",
    );
    expect(screen.queryByText(/자동이체/)).toBeNull();
  });
});
