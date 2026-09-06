import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import diagnosisFixture from "@/fixtures/diagnosis.json";
import type { DiagnosedCard } from "@/types/api";

import DiagnosisSummary from "./DiagnosisSummary";

const cards = (diagnosisFixture as unknown as { cards: DiagnosedCard[] }).cards;

describe("진단 요약", () => {
  // Agent 를 고르기 전에 "지금 내 계좌에 무슨 건이 있는가"를 먼저 본다 — 그것이 어떤
  // Agent 가 필요한지 정하는 근거다. 상세 근거는 협업 카드 안에 그대로 남는다.
  it("해당하는 건을 제목과 요약으로 보여준다", () => {
    render(<DiagnosisSummary cards={cards} />);

    expect(screen.getByText("자동이체 출금계좌를 옮길 수 있다")).toBeVisible();
    expect(screen.getByText(/매달 3건 · 1,118,000원/)).toBeVisible();
    expect(screen.getByText("⚠ 이상거래 의심")).toBeVisible();
  });

  it("해당하는 건 수를 센다", () => {
    render(<DiagnosisSummary cards={cards} />);

    expect(screen.getByRole("region", { name: "금융상황 진단" })).toBeVisible();
    expect(screen.getByText(/확인된 건 2개/)).toBeVisible();
  });

  it("해당 없는 진단은 세지도 보여주지도 않는다", () => {
    const [first] = cards;
    const inactive: DiagnosedCard = {
      ...first,
      card: { ...first.card, actionable: false, title: "해당 없는 건" },
    };

    render(<DiagnosisSummary cards={[inactive]} />);

    expect(screen.queryByText("해당 없는 건")).toBeNull();
    expect(screen.getByText(/처리할 건이 없습니다/)).toBeVisible();
  });
});
