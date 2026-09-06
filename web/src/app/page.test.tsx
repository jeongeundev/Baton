import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getNetwork, startSession } from "@/lib/api";

import Page from "./page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getNetwork: vi.fn(), startSession: vi.fn() };
});

const START_LABEL = "마이데이터 연결하고 시작";
const OPEN_LABEL = "진행 중인 Workspace 열기";
const CONSOLE_LABEL = "기관 콘솔 열기";

describe("Home", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(startSession).mockReset();
    vi.mocked(getNetwork).mockReset();
  });

  // 사용자는 둘이다 — 등록된 Agent 로 일을 시키는 소비자와, Agent 를 등록해 그 일을
  // 이어받는 기관. 첫 화면은 어느 쪽인지만 고르게 하고 둘을 대등하게 둔다.
  it("금융소비자와 금융기관 두 갈래를 대등하게 둔다", () => {
    render(<Page />);

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("BATON");
    const consumer = screen.getByRole("region", { name: "금융소비자" });
    const institution = screen.getByRole("region", { name: "금융기관" });
    expect(within(consumer).getByRole("link", { name: START_LABEL })).toHaveAttribute(
      "href",
      "/connect",
    );
    expect(within(institution).getByRole("link", { name: CONSOLE_LABEL })).toHaveAttribute(
      "href",
      "/corp",
    );
  });

  // 금융정보를 가져오는 일은 무엇을 가져오는지 밝힌 뒤에 일어난다 — 첫 화면은 세션을 만들지
  // 않고, 서버도 읽지 않는다
  it("서버를 전혀 읽지 않는다", () => {
    render(<Page />);

    expect(getNetwork).not.toHaveBeenCalled();
    expect(startSession).not.toHaveBeenCalled();
  });

  it("Agent·능력·협업·합성 데이터 안내는 본문에 두지 않는다", () => {
    render(<Page />);

    expect(screen.queryByText(/등록된 Agent/)).toBeNull();
    expect(screen.queryByText(/빈 역할/)).toBeNull();
    expect(screen.queryByText(/자동이체/)).toBeNull();
    expect(screen.queryByText(/합성 데이터/)).toBeNull();
  });

  // 디렉토리는 두 흐름 안으로 흡수됐다 — 흐름 밖에 선 세 번째 화면을 다시 만들지 않는다
  it("두 갈래 밖으로 새는 진입을 두지 않는다", () => {
    render(<Page />);

    expect(screen.queryByRole("link", { name: /디렉토리/ })).toBeNull();
    expect(screen.getAllByRole("link")).toHaveLength(2);
  });

  it("진행 중인 Workspace 가 없으면 여는 길도 두지 않는다", () => {
    render(<Page />);

    expect(screen.queryByRole("link", { name: OPEN_LABEL })).toBeNull();
  });

  it("진행 중인 Workspace 가 있으면 시작 옆에서 이어갈 수 있다", () => {
    localStorage.setItem("baton.session_id", "session-9");
    render(<Page />);

    expect(screen.getByRole("link", { name: OPEN_LABEL })).toHaveAttribute(
      "href",
      "/session/session-9",
    );
    expect(screen.getByRole("link", { name: START_LABEL })).toBeInTheDocument();
  });
});
