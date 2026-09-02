import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import journeyFixture from "@/fixtures/events.json";
import requestsFixture from "@/fixtures/requests.json";
import { ackRequest } from "@/lib/api";
import type { AuditEvent, CompanyRequest } from "@/types/api";

import RequestInbox from "./RequestInbox";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, ackRequest: vi.fn() };
});

// step 0 이 서버에서 캡처한 은행A 요청함과 감사 이벤트다
const journey = journeyFixture as unknown as AuditEvent[];
const [request] = requestsFixture.items as unknown as CompanyRequest[];
const blocked = journey.find((event) => event.type === "field_blocked")!;
// 차단은 여정에서 명의보호에만 일어났다 — 은행A 의 차단은 그 이벤트에서 파생시킨다
const blockedForBankA: AuditEvent = {
  ...blocked,
  detail: { ...blocked.detail, agent_id: "bank-a", blocked_fields: ["victim.email"] },
};

describe("RequestInbox", () => {
  beforeEach(() => vi.clearAllMocks());

  it("도착한 요청의 서버 라벨과 전달받은 필드 경로를 표시한다", () => {
    render(<RequestInbox sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} onAcknowledged={vi.fn()} />);

    expect(screen.getByText(request.title)).toBeVisible();
    expect(screen.getByText(request.status_label)).toBeVisible();
    expect(screen.getByText(request.receipt_number!)).toBeVisible();
    for (const field of request.fields) expect(screen.getByText(field)).toBeVisible();
    expect(screen.getByText(new RegExp(`${request.elapsed_ms}ms`))).toBeVisible();
  });

  it("접수 확인 성공 후 셸의 재조회 함수를 호출한다", async () => {
    const onAcknowledged = vi.fn();
    vi.mocked(ackRequest).mockResolvedValue({} as never);
    render(<RequestInbox sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} onAcknowledged={onAcknowledged} />);

    fireEvent.click(screen.getByRole("button", { name: "접수 확인" }));

    await waitFor(() => expect(ackRequest).toHaveBeenCalledWith("session-1", "bank-a", request.work_id));
    expect(onAcknowledged).toHaveBeenCalledOnce();
  });

  it("종착 결과와 이미 확인된 요청에는 접수 확인 버튼을 표시하지 않는다", () => {
    render(<RequestInbox
      sessionId="session-1"
      agentId="fss-relief"
      requests={[
        { ...request, work_id: "draft", result_type: "draft_received", status_label: "초안 수령" },
        { ...request, work_id: "confirmed", status: "confirmed", status_label: "확인됨" },
      ]}
      events={[]}
      onAcknowledged={vi.fn()}
    />);

    expect(screen.queryByRole("button", { name: "접수 확인" })).not.toBeInTheDocument();
  });

  it("차단 이벤트가 없으면 차단 항목 영역을 표시하지 않는다", () => {
    render(<RequestInbox sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} onAcknowledged={vi.fn()} />);
    expect(screen.queryByText("차단된 항목")).not.toBeInTheDocument();
  });

  it("현재 기관의 차단 이벤트가 있을 때만 차단 필드를 표시한다", () => {
    render(<RequestInbox
      sessionId="session-1"
      agentId="bank-a"
      requests={[request]}
      events={[blocked, blockedForBankA]}
      onAcknowledged={vi.fn()}
    />);

    expect(screen.getByText("차단된 항목")).toBeVisible();
    expect(screen.getByText("victim.email")).toBeVisible();
    expect(screen.queryByText("address")).not.toBeInTheDocument();
  });
});
