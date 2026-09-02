import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import worksFixture from "@/fixtures/works-awaiting-input.json";
import { submitReportNumber } from "@/lib/api";
import type { Work } from "@/types/api";

import PoliceReportForm from "./PoliceReportForm";

// step 0 이 서버에서 캡처한 실제 경찰 신고 Work 다 — 접수번호 저장 결과는 여기서 파생시킨다
const police = (worksFixture.items as unknown as Work[]).find((work) => work.kind === "police_report")!;

vi.mock("@/lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/api")>(),
  submitReportNumber: vi.fn(),
}));

describe("PoliceReportForm", () => {
  beforeEach(() => vi.mocked(submitReportNumber).mockReset());

  it("접수번호가 비면 제출을 막고 값이 있으면 경찰 신고 Work 전용 API로 보낸다", async () => {
    vi.mocked(submitReportNumber).mockResolvedValue({
      ...police, status: "filed", status_label: "접수됨",
      detail: { ...police.detail, report_number: "2026-001" },
    });
    const onSubmitted = vi.fn();
    render(<PoliceReportForm sessionId="session-1" workId={police.id} onSubmitted={onSubmitted} />);

    const button = screen.getByRole("button", { name: "사건접수번호 저장" });
    expect(button).toBeDisabled();
    fireEvent.change(screen.getByLabelText("사건접수번호"), { target: { value: "2026-001" } });
    expect(button).toBeEnabled();
    fireEvent.click(button);

    await waitFor(() => expect(submitReportNumber).toHaveBeenCalledWith("session-1", police.id, "2026-001"));
    expect(onSubmitted).toHaveBeenCalledOnce();
  });
});
