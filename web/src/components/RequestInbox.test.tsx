import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ackRequest } from "@/lib/api";
import type { AuditEvent, CompanyRequest } from "@/types/api";

import RequestInbox from "./RequestInbox";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, ackRequest: vi.fn() };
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
  fields: ["victim_name", "damage_transfer.amount_krw"],
};

function event(type: string, detail: Record<string, unknown>): AuditEvent {
  return {
    id: 1,
    session_id: "session-1",
    occurred_at: "2026-08-25T14:00:00Z",
    actor: "hub",
    type,
    work_id: "work-1",
    detail,
  };
}

describe("RequestInbox", () => {
  beforeEach(() => vi.clearAllMocks());

  it("도착한 요청의 서버 라벨과 전달받은 필드 경로를 표시한다", () => {
    render(<RequestInbox sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} onAcknowledged={vi.fn()} />);

    expect(screen.getByText("은행A 피해구제 신청")).toBeVisible();
    expect(screen.getByText("접수됨")).toBeVisible();
    expect(screen.getByText("BA-2026-001")).toBeVisible();
    expect(screen.getByText("victim_name")).toBeVisible();
    expect(screen.getByText("damage_transfer.amount_krw")).toBeVisible();
    expect(screen.getByText(/2,345ms/)).toBeVisible();
  });

  it("접수 확인 성공 후 셸의 재조회 함수를 호출한다", async () => {
    const onAcknowledged = vi.fn();
    vi.mocked(ackRequest).mockResolvedValue({} as never);
    render(<RequestInbox sessionId="session-1" agentId="bank-a" requests={[request]} events={[]} onAcknowledged={onAcknowledged} />);

    fireEvent.click(screen.getByRole("button", { name: "접수 확인" }));

    await waitFor(() => expect(ackRequest).toHaveBeenCalledWith("session-1", "bank-a", "work-1"));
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
      events={[
        event("field_blocked", { agent_id: "bank-b", blocked_fields: ["other.field"] }),
        event("field_blocked", { agent_id: "bank-a", blocked_fields: ["victim.email"] }),
      ]}
      onAcknowledged={vi.fn()}
    />);

    expect(screen.getByText("차단된 항목")).toBeVisible();
    expect(screen.getByText("victim.email")).toBeVisible();
    expect(screen.queryByText("other.field")).not.toBeInTheDocument();
  });
});
