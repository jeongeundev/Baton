import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import diagnosisFixture from "@/fixtures/diagnosis.json";
import type { DiagnosisResponse } from "@/types/api";

import DiagnosisCard from "./DiagnosisCard";

// step 0 이 서버에서 캡처한 실제 진단 응답이다 — 요약 문구도 신호 라벨도 서버가 만든다
const suspiciousDiagnosis = diagnosisFixture as unknown as DiagnosisResponse;
const amount = (value: number) => `${value.toLocaleString("ko-KR")}원`;

describe("진단 카드", () => {
  it("서버가 만든 요약과 진단 근거를 표시한다", () => {
    const { card, work } = suspiciousDiagnosis;
    render(<DiagnosisCard diagnosis={suspiciousDiagnosis} />);

    expect(screen.getByRole("heading", { name: card.summary })).toBeVisible();
    expect(screen.getByText(amount(card.transaction!.amount_krw))).toBeVisible();
    expect(screen.getByText(card.transaction!.counterparty_masked)).toBeVisible();
    for (const signal of card.signals) expect(screen.getByText(signal.label)).toBeVisible();
    expect(screen.getByText(amount(card.baseline.withdrawal_max_krw))).toBeVisible();
    expect(screen.getByText(amount(card.baseline.withdrawal_median_krw))).toBeVisible();
    expect(screen.getByText(`${card.baseline.reviewed_count}건`)).toBeVisible();
    expect(screen.getByText(
      `${card.baseline.period.from_date}–${card.baseline.period.to_date}`,
    )).toBeVisible();
    expect(screen.getByText(work!.status_label)).toBeVisible();
  });

  it("이상거래가 없는 응답도 거래 상세 없이 표시한다", () => {
    // 여정에는 없는 상태다 — 실제 응답의 키 구조에서 파생시킨다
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
            workflow_id: null,
          },
          work: null,
        }}
      />,
    );

    expect(screen.getByRole("heading", { name: /이상거래 없음/ })).toBeVisible();
    expect(screen.queryByText(amount(suspiciousDiagnosis.card.transaction!.amount_krw))).not.toBeInTheDocument();
  });
});
