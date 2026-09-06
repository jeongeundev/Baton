import { render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import networkFixture from "@/fixtures/network.json";
import { ApiError, getNetwork } from "@/lib/api";
import type { Network } from "@/types/api";

import Page from "./page";

const network = networkFixture as unknown as Network;

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getNetwork: vi.fn() };
});

describe("Agent 디렉토리", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(getNetwork).mockReset().mockResolvedValue(network);
  });

  // 메인에서 뺀 상세 — 전체 Agent, 능력 빈 자리, 네트워크 전체 협업 예시가 여기 산다
  it("등록된 Agent 와 그 능력을 모두 보여준다", async () => {
    render(<Page />);

    const bankA = await screen.findByRole("article", { name: "은행A (주거래·송금 은행)" });
    expect(within(bankA).getByText("자동이체 출금계좌 해지")).toBeInTheDocument();
    expect(within(bankA).getByText("피해구제 신청 접수")).toBeInTheDocument();
  });

  it("네트워크 전체에서 성립하는 협업 예시를 보여준다", async () => {
    render(<Page />);

    expect(await screen.findByRole("article", { name: "자동이체 출금계좌 이동" })).toBeInTheDocument();
    expect(screen.getByRole("article", { name: "보이스피싱 긴급 대응" })).toBeInTheDocument();
  });

  it("아직 아무도 맡지 않은 능력을 지목한다", async () => {
    render(<Page />);

    expect(await screen.findByText(/아직 아무 기관도 맡지 않은 능력/)).toBeInTheDocument();
  });

  // 콘솔에서 등록한 Agent 는 그 세션 소유다 — 디렉토리도 같은 세션으로 읽어야 보인다
  it("세션이 있으면 그 세션이 등록한 기관까지 포함해 읽는다", async () => {
    localStorage.setItem("baton.session_id", "session-9");
    render(<Page />);

    await waitFor(() => expect(getNetwork).toHaveBeenCalledWith("session-9"));
  });

  it("세션이 없으면 seed 네트워크만 읽는다", async () => {
    render(<Page />);

    await waitFor(() => expect(getNetwork).toHaveBeenCalledWith(null));
  });

  it("불러오지 못하면 사유를 보여준다", async () => {
    vi.mocked(getNetwork).mockRejectedValue(new ApiError(503, "upstream", "서버에 연결하지 못했습니다"));
    render(<Page />);

    expect(await screen.findByRole("alert")).toHaveTextContent("서버에 연결하지 못했습니다");
  });
});
