import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Work } from "@/types/api";

import CompletionSummary from "./CompletionSummary";

vi.mock("@/lib/api");

const base: Work = {
  id: "work-1", session_id: "session-1", kind: "delegation", title: "피해구제 신청 접수",
  status: "filed", agent_id: "bank-a", due_at: null, detail: {},
  created_at: "2026-08-25T14:00:00", updated_at: "2026-08-25T14:01:00",
  workflow_id: "fraud_emergency", result_type: null, status_label: "접수됨",
};

describe("완료 요약", () => {
  it("Work에 실제 접수번호가 있는 기관만 집계하고 남은 시한을 강조한다", () => {
    const works: Work[] = [
      { ...base, detail: { receipt_number: "BA-DEMO-001", elapsed_ms: 1200 } },
      { ...base, id: "work-2", title: "추가 접수", detail: { receipt_number: "BA-DEMO-002" } },
      { ...base, id: "work-3", agent_id: "bank-b", title: "지급정지", status: "failed", detail: { receipt_number: "STALE-001" } },
      {
        ...base, id: "deadline-1", kind: "deadline", agent_id: null,
        title: "서면 신청서류 제출", status: "in_progress", due_at: "2026-08-28",
        detail: { required_attachment: "신분증 사본" }, status_label: "진행 중",
      },
    ];

    render(<CompletionSummary works={works} />);

    expect(screen.getByText("접수된 기관 1곳")).toBeVisible();
    expect(screen.getByText("접수번호 2개")).toBeVisible();
    expect(screen.getByText("BA-DEMO-001")).toBeVisible();
    expect(screen.getByText("BA-DEMO-002")).toBeVisible();
    expect(screen.queryByText("STALE-001")).not.toBeInTheDocument();
    expect(screen.queryByText("접수된 기관 2곳")).not.toBeInTheDocument();
    expect(screen.getByText(/신청서류\(신분증 사본 포함\) 제출/)).toBeVisible();
    expect(screen.getByText(/은행이 요청하면 사건사고사실확인원 추가/)).toBeVisible();
    expect(screen.queryByText(/초|분 경과/)).not.toBeInTheDocument();
  });

  it("미완료 시한 Work가 없으면 남은 시한을 만들지 않는다", () => {
    render(<CompletionSummary works={[base]} />);

    expect(screen.queryByText("남은 시한")).not.toBeInTheDocument();
  });
});
