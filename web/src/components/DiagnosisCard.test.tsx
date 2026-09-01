import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { DiagnosisResponse } from "@/types/api";

import DiagnosisCard from "./DiagnosisCard";

const suspiciousDiagnosis: DiagnosisResponse = {
  card: {
    suspicious: true,
    transaction: {
      occurred_at: "2026-08-25T14:02:00",
      amount_krw: 4_980_000,
      channel: "오픈뱅킹",
      counterparty_masked: "박*훈",
    },
    signals: [
      {
        id: "amount_outlier",
        label: "평소 최대 출금액을 크게 넘는 금액",
        evidence: {},
      },
    ],
    baseline: {
      withdrawal_max_krw: 650_000,
      withdrawal_median_krw: 180_000,
      reviewed_count: 8,
      period: { from_date: "20260527", to_date: "20260825" },
    },
    confidence: "high",
    summary: "⚠ 이상거래 의심: 오늘 14:02 498만원 이체 — 평소 패턴과 다름",
    workflow_id: "fraud_emergency",
  },
  work: {
    id: "work-1",
    session_id: "session-1",
    kind: "diagnosis",
    title: "진단",
    status: "diagnosed",
    agent_id: null,
    due_at: null,
    detail: {},
    created_at: "2026-08-25T14:03:00",
    updated_at: "2026-08-25T14:03:00",
    workflow_id: "fraud_emergency",
    result_type: null,
    status_label: "진단됨",
  },
};

describe("진단 카드", () => {
  it("서버가 만든 요약과 진단 근거를 표시한다", () => {
    render(<DiagnosisCard diagnosis={suspiciousDiagnosis} />);

    expect(screen.getByRole("heading", { name: suspiciousDiagnosis.card.summary })).toBeVisible();
    expect(screen.getByText("4,980,000원")).toBeVisible();
    expect(screen.getByText("평소 최대 출금액을 크게 넘는 금액")).toBeVisible();
    expect(screen.getByText("650,000원")).toBeVisible();
    expect(screen.getByText("180,000원")).toBeVisible();
    expect(screen.getByText("8건")).toBeVisible();
    expect(screen.getByText("20260527–20260825")).toBeVisible();
    expect(screen.getByText("진단됨")).toBeVisible();
  });

  it("이상거래가 없는 응답도 거래 상세 없이 표시한다", () => {
    render(
      <DiagnosisCard
        diagnosis={{
          card: {
            ...suspiciousDiagnosis.card,
            suspicious: false,
            transaction: null,
            signals: [],
            confidence: "low",
            summary: "이상거래 없음 — 최근 출금 8건이 평소 패턴 안에 있다",
          },
          work: null,
        }}
      />,
    );

    expect(screen.getByRole("heading", { name: /이상거래 없음/ })).toBeVisible();
    expect(screen.queryByText("4,980,000원")).not.toBeInTheDocument();
  });
});
