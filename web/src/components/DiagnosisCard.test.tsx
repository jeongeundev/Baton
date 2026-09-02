import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import diagnosisFixture from "@/fixtures/diagnosis.json";
import type { DiagnosisResponse, FraudDiagnosisCard } from "@/types/api";

import DiagnosisCard from "./DiagnosisCard";

// step 0 이 서버에서 캡처한 실제 진단 응답이다 — 요약 문구도 신호 라벨도 서버가 만든다
const diagnosis = diagnosisFixture as unknown as DiagnosisResponse;
// 진단은 성립한 workflow 마다 카드를 준다 — 사기 상세를 보는 것은 이 카드 한 장이다
const fraud = diagnosis.cards.find((item) => item.card.workflow_id === "fraud_emergency")!;
const fraudCard = fraud.card as FraudDiagnosisCard;
const amount = (value: number) => `${value.toLocaleString("ko-KR")}원`;

describe("진단 카드", () => {
  it("서버가 만든 제목·요약과 사기 진단 근거를 표시한다", () => {
    render(<DiagnosisCard card={fraud.card} work={fraud.work} />);

    expect(screen.getByRole("heading", { name: fraud.card.title })).toBeVisible();
    expect(screen.getByText(fraud.card.summary)).toBeVisible();
    expect(screen.getByText(amount(fraudCard.transaction!.amount_krw))).toBeVisible();
    expect(screen.getByText(fraudCard.transaction!.counterparty_masked)).toBeVisible();
    for (const signal of fraudCard.signals) expect(screen.getByText(signal.label)).toBeVisible();
    expect(screen.getByText(amount(fraudCard.baseline.withdrawal_max_krw))).toBeVisible();
    expect(screen.getByText(amount(fraudCard.baseline.withdrawal_median_krw))).toBeVisible();
    expect(screen.getByText(`${fraudCard.baseline.reviewed_count}건`)).toBeVisible();
    expect(screen.getByText(
      `${fraudCard.baseline.period.from_date}–${fraudCard.baseline.period.to_date}`,
    )).toBeVisible();
    expect(screen.getByText(fraud.work!.status_label)).toBeVisible();
  });

  it("이상거래가 없는 응답도 거래 상세 없이 표시한다", () => {
    // 여정에는 없는 상태다 — 실제 응답의 키 구조에서 파생시킨다
    const calm: FraudDiagnosisCard = {
      ...fraudCard,
      actionable: false,
      suspicious: false,
      transaction: null,
      signals: [],
      confidence: "low",
      title: "이상거래 없음",
      summary: "최근 출금 23건이 평소 패턴 안에 있다",
    };

    render(<DiagnosisCard card={calm} work={null} />);

    expect(screen.getByRole("heading", { name: "이상거래 없음" })).toBeVisible();
    expect(screen.queryByText(amount(fraudCard.transaction!.amount_krw))).not.toBeInTheDocument();
  });

  it("다른 workflow 의 카드는 공통 계약만 그린다", () => {
    // 카드 안이 어떻게 생겼는지는 workflow 소관이다 — 화면은 사기 상세를 지어내지 않는다
    render(
      <DiagnosisCard
        card={{
          workflow_id: "some_other_workflow",
          title: "다른 업무",
          summary: "이 업무의 근거는 사기 진단과 다르게 생겼다",
          actionable: true,
        }}
        work={null}
      />,
    );

    expect(screen.getByRole("heading", { name: "다른 업무" })).toBeVisible();
    expect(screen.getByText("이 업무의 근거는 사기 진단과 다르게 생겼다")).toBeVisible();
    expect(screen.queryByText("감지 신호")).not.toBeInTheDocument();
    expect(screen.queryByText("평소 패턴 근거")).not.toBeInTheDocument();
  });
});
