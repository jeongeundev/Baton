import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import awaitingInputFixture from "@/fixtures/works-awaiting-input.json";
import type { Work } from "@/types/api";

import WorkBoard from "./WorkBoard";

vi.mock("@/lib/api");

function work(overrides: Partial<Work>): Work {
  return {
    id: "work-1",
    session_id: "session-1",
    kind: "delegation",
    title: "피해구제 신청 초안",
    status: "filed",
    agent_id: "fss-relief",
    due_at: null,
    detail: { wave: 1, receipt_number: "FSS-DRAFT-1" },
    created_at: "2026-08-25T14:00:00",
    updated_at: "2026-08-25T14:01:00",
    workflow_id: "fraud_emergency",
    result_type: "draft_received",
    status_label: "초안 수령",
    ...overrides,
  };
}

describe("WorkBoard", () => {
  afterEach(() => vi.useRealTimers());

  it("위임 Work의 기관·웨이브·접수번호와 서버 status_label을 그대로 표시한다", () => {
    render(<WorkBoard works={[work({})]} />);

    expect(screen.getByText("금감원 피해구제")).toBeVisible();
    expect(screen.getByText("웨이브 1")).toBeVisible();
    expect(screen.getByText("FSS-DRAFT-1")).toBeVisible();
    expect(screen.getByText("초안 수령")).toBeVisible();
  });

  it("시한 Work에 서버 due_at의 남은 일수와 법적 근거·첨부·공휴일 미반영을 표시한다", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 7, 25, 12));
    render(<WorkBoard works={[work({
      kind: "deadline",
      title: "피해구제 서면 서류 제출",
      agent_id: null,
      due_at: "2026-08-28",
      detail: {
        legal_basis: "시행령 제3조제2항 후단",
        required_attachment: "피해자의 신분증 사본 1부",
        holidays_considered: false,
      },
      result_type: null,
      status_label: "대응중",
    })]} />);

    expect(screen.getByText("2026-08-28")).toBeVisible();
    expect(screen.getByText("D-3")).toBeVisible();
    expect(screen.getByText("시행령 제3조제2항 후단")).toBeVisible();
    expect(screen.getByText("피해자의 신분증 사본 1부")).toBeVisible();
    expect(screen.getByText("공휴일은 반영하지 않은 근사치")).toBeVisible();
  });

  it("실패 Work의 서버 코드와 메시지를 표시한다", () => {
    render(<WorkBoard works={[work({
      status: "failed",
      status_label: "실패",
      detail: { code: "relay_source_failed", message: "은행A 접수번호가 없습니다" },
    })]} />);

    expect(screen.getByText("relay_source_failed")).toBeVisible();
    expect(screen.getByText("은행A 접수번호가 없습니다")).toBeVisible();
  });

  it("추가 확인 대기 Work를 서버 status_label 그대로 구분해 보여준다", () => {
    render(<WorkBoard works={awaitingInputFixture.items as unknown as Work[]} />);

    const label = screen.getByText("추가 확인 대기");
    expect(label).toBeVisible();
    expect(label.closest("article")).toHaveAttribute(
      "id",
      "work-7eb4d7bb52344af1931c8c782d6d13e5",
    );
  });
});
