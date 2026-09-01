import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { submitReportNumber } from "@/lib/api";

import PoliceReportForm from "./PoliceReportForm";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/api")>(),
  submitReportNumber: vi.fn(),
}));

describe("PoliceReportForm", () => {
  beforeEach(() => vi.mocked(submitReportNumber).mockReset());

  it("접수번호가 비면 제출을 막고 값이 있으면 경찰 신고 Work 전용 API로 보낸다", async () => {
    vi.mocked(submitReportNumber).mockResolvedValue({
      id: "police-1", session_id: "session-1", kind: "police_report", title: "경찰 신고",
      status: "filed", agent_id: null, due_at: null, detail: { report_number: "2026-001" },
      created_at: "2026-08-25T14:00:00", updated_at: "2026-08-25T14:01:00",
      workflow_id: null, result_type: null, status_label: "접수됨",
    });
    const onSubmitted = vi.fn();
    render(<PoliceReportForm sessionId="session-1" workId="police-1" onSubmitted={onSubmitted} />);

    const button = screen.getByRole("button", { name: "사건접수번호 저장" });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByLabelText("사건접수번호"), { target: { value: "2026-001" } });
    expect(button).toBeEnabled();
    fireEvent.click(button);

    await waitFor(() => expect(submitReportNumber).toHaveBeenCalledWith("session-1", "police-1", "2026-001"));
    expect(onSubmitted).toHaveBeenCalledOnce();
  });
});
