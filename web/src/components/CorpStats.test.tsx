import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, getStats } from "@/lib/api";
import type { AuditEvent, CompanyRequest } from "@/types/api";

import CorpStats from "./CorpStats";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getStats: vi.fn() };
});

const request: CompanyRequest = {
  work_id: "work-1",
  title: "은행A 피해구제 신청",
  status: "filed",
  status_label: "접수됨",
  result_type: null,
  created_at: "2026-08-25T14:00:00Z",
  updated_at: "2026-08-25T14:00:02Z",
  elapsed_ms: 2345,
  receipt_number: "BA-2026-001",
  fields: ["victim_name"],
};

function event(id: number, type: string, detail: Record<string, unknown>, workId = "work-1"): AuditEvent {
  return {
    id,
    session_id: "session-1",
    occurred_at: "2026-08-25T14:00:00Z",
    actor: "hub",
    type,
    work_id: workId,
    detail,
  };
}

describe("CorpStats", () => {
  beforeEach(() => vi.clearAllMocks());

  it("이 허브를 통해 접수한 요청 총계와 상태별 건수를 표시한다", async () => {
    vi.mocked(getStats).mockResolvedValue({
      agent_id: "bank-a",
      total: 3,
      by_status: { filed: 2, confirmed: 1 },
    });

    render(<CorpStats sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} />);

    expect(await screen.findByText("3")).toBeVisible();
    expect(screen.getByText("이 허브를 통해 접수한 요청")).toBeVisible();
    expect(screen.getByText("접수됨")).toBeVisible();
    expect(screen.getByText("2")).toBeVisible();
    expect(screen.getByText("confirmed")).toBeVisible();
    expect(screen.getByText("1")).toBeVisible();
    await waitFor(() => expect(getStats).toHaveBeenCalledWith("session-1", "bank-a"));
  });

  it("현재 기관 관련 이벤트가 들어오면 현황을 다시 조회한다", async () => {
    vi.mocked(getStats).mockResolvedValue({ agent_id: "bank-a", total: 1, by_status: { filed: 1 } });
    const { rerender } = render(
      <CorpStats sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} />,
    );
    await waitFor(() => expect(getStats).toHaveBeenCalledTimes(1));

    rerender(<CorpStats
      sessionId="session-1"
      agentId="bank-a"
      requests={[request]}
      events={[event(2, "work_updated", {})]}
    />);

    await waitFor(() => expect(getStats).toHaveBeenCalledTimes(2));
  });

  it("접수한 요청이 없으면 0과 빈 상태를 함께 표시한다", async () => {
    vi.mocked(getStats).mockResolvedValue({ agent_id: "bank-a", total: 0, by_status: {} });

    render(<CorpStats sessionId="session-1" agentId="bank-a" requests={[]} events={[]} />);

    expect(await screen.findByText("0")).toBeVisible();
    expect(screen.getByText("아직 접수한 요청이 없습니다.")).toBeVisible();
  });

  it("현황을 불러오지 못하면 사유를 표시하고 총계를 0으로 단정하지 않는다", async () => {
    vi.mocked(getStats).mockRejectedValue(new ApiError(500, "stats_failed", "현황을 불러오지 못했습니다"));

    render(<CorpStats sessionId="session-1" agentId="bank-a" requests={[]} events={[]} />);

    expect(await screen.findByRole("alert")).toHaveTextContent("현황을 불러오지 못했습니다");
    expect(screen.queryByText("0")).toBeNull();
  });

  it("같은 상태에 종착 결과가 섞여도 상태 자체의 라벨을 쓴다", async () => {
    vi.mocked(getStats).mockResolvedValue({ agent_id: "bank-a", total: 2, by_status: { filed: 2 } });
    const drafted: CompanyRequest = {
      ...request,
      work_id: "work-2",
      result_type: "draft_received",
      status_label: "초안 수령",
    };

    render(<CorpStats sessionId="session-1" agentId="bank-a" requests={[drafted, request]} events={[]} />);

    expect(await screen.findByText("접수됨")).toBeVisible();
    expect(screen.queryByText("초안 수령")).toBeNull();
  });
});
