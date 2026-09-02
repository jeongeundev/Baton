import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import journeyFixture from "@/fixtures/events.json";
import requestsFixture from "@/fixtures/requests.json";
import statsFixture from "@/fixtures/stats.json";
import { ApiError, getStats } from "@/lib/api";
import type { AuditEvent, CompanyRequest, CompanyStats } from "@/types/api";

import CorpStats from "./CorpStats";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getStats: vi.fn() };
});

// step 0 이 서버에서 캡처한 은행A 요청함·현황과 감사 이벤트다
const journey = journeyFixture as unknown as AuditEvent[];
const [request] = requestsFixture.items as unknown as CompanyRequest[];
const stats = statsFixture as CompanyStats;
const workUpdated = journey.find(
  (event) => event.type === "work_updated" && event.work_id === request.work_id,
)!;

describe("CorpStats", () => {
  beforeEach(() => vi.clearAllMocks());

  it("이 허브를 통해 접수한 요청 총계와 상태별 건수를 표시한다", async () => {
    // 여정은 기관별 1건으로 끝난다 — 여러 건이 쌓인 현황은 실제 응답에서 파생시킨다
    vi.mocked(getStats).mockResolvedValue({ ...stats, total: 3, by_status: { filed: 2, confirmed: 1 } });

    render(<CorpStats sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} />);

    expect(await screen.findByText("3")).toBeVisible();
    expect(screen.getByText("이 허브를 통해 접수한 요청")).toBeVisible();
    expect(screen.getByText(request.status_label)).toBeVisible();
    expect(screen.getByText("2")).toBeVisible();
    expect(screen.getByText("confirmed")).toBeVisible();
    expect(screen.getByText("1")).toBeVisible();
    await waitFor(() => expect(getStats).toHaveBeenCalledWith("session-1", "bank-a"));
  });

  it("현재 기관 관련 이벤트가 들어오면 현황을 다시 조회한다", async () => {
    vi.mocked(getStats).mockResolvedValue(stats);
    const { rerender } = render(
      <CorpStats sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} />,
    );
    await waitFor(() => expect(getStats).toHaveBeenCalledTimes(1));

    rerender(<CorpStats
      sessionId="session-1"
      agentId="bank-a"
      requests={[request]}
      events={[workUpdated]}
    />);

    await waitFor(() => expect(getStats).toHaveBeenCalledTimes(2));
  });

  it("접수한 요청이 없으면 0과 빈 상태를 함께 표시한다", async () => {
    vi.mocked(getStats).mockResolvedValue({ ...stats, total: 0, by_status: {} });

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

  it("같은 상태에 종착 결과가 섞여도 접수 요청의 라벨을 쓴다", async () => {
    vi.mocked(getStats).mockResolvedValue({ ...stats, total: 2, by_status: { filed: 2 } });
    const drafted: CompanyRequest = {
      ...request,
      work_id: "work-2",
      result_type: "draft_received",
      status_label: "초안 수령",
    };

    render(<CorpStats sessionId="session-1" agentId="bank-a" requests={[drafted, request]} events={[]} />);

    expect(await screen.findByText(request.status_label)).toBeVisible();
    expect(screen.queryByText("초안 수령")).toBeNull();
  });
});
