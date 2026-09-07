import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import turnFixture from "@/fixtures/consult-turn.json";
import type { AdvisorAnswer, ConsultResponse, ConsultTurnResult } from "@/types/api";

import AdvisorAnswerCard from "./AdvisorAnswerCard";

const turn = (turnFixture as unknown as ConsultTurnResult).turn;
const cardA = turn.responses[0];

describe("AdvisorAnswerCard", () => {
  it("이 AI 가 어느 영역의 무엇을 검토했는지 답과 함께 보여준다", () => {
    render(<AdvisorAnswerCard response={cardA} />);
    const answer = cardA.data as AdvisorAnswer;

    expect(screen.getByText(cardA.name)).toBeInTheDocument();
    expect(
      screen.getByText(
        new RegExp(
          `${answer.institution} ${answer.domain} 상품 ${answer.catalog_size}건을 검토해`,
        ),
      ),
    ).toBeInTheDocument();
  });

  // 추천만 보여주면 챗봇 창 하나와 다를 게 없다 — 무엇이 나갔는지가 같은 카드에 있어야 한다
  it("전달된 항목을 화면 말로 옮겨 보여준다", () => {
    render(<AdvisorAnswerCard response={cardA} />);

    expect(screen.getByText(/목적/)).toBeInTheDocument();
    expect(screen.getByText(/연회비 상한/)).toBeInTheDocument();
  });

  // 핵심 수치는 영역마다 다르다 — 화면은 기관이 정한 headline 한 줄만 읽는다
  it("추천 상품의 이름·핵심 수치·근거와 출처 상품코드를 보여준다", () => {
    render(<AdvisorAnswerCard response={cardA} />);
    const product = (cardA.data as AdvisorAnswer).recommendations[0];

    expect(screen.getByText(product.name)).toBeInTheDocument();
    expect(screen.getByText(product.headline)).toBeInTheDocument();
    expect(screen.getByText(product.match_reason)).toBeInTheDocument();
    expect(screen.getByText(new RegExp(product.product_id))).toBeInTheDocument();
  });

  it("이 회사가 받지 않는 항목은 차단으로 표시한다", () => {
    const blocked: ConsultResponse = {
      ...cardA,
      blocked_fields: ["constraints.card_type"],
    };
    render(<AdvisorAnswerCard response={blocked} />);

    expect(screen.getByText(/카드 종류 — 이 기관이 받는 항목이 아닙니다/)).toBeInTheDocument();
  });

  it("찾지 못했으면 사유를 그대로 전한다", () => {
    const empty: ConsultResponse = {
      ...cardA,
      data: {
        ...(cardA.data as AdvisorAnswer),
        matched: false,
        recommendations: [],
        no_match_reason: "대한항공 마일리지 상품을 취급하지 않는다",
      },
    };
    render(<AdvisorAnswerCard response={empty} />);

    expect(screen.getByText("대한항공 마일리지 상품을 취급하지 않는다")).toBeInTheDocument();
  });

  it("응답을 받지 못하면 실패 사유를 보여준다", () => {
    const failed: ConsultResponse = {
      ...cardA,
      status: "failed",
      data: {},
      error: "에이전트 처리 중 오류가 발생했다",
    };
    render(<AdvisorAnswerCard response={failed} />);

    expect(screen.getByText("에이전트 처리 중 오류가 발생했다")).toBeInTheDocument();
  });
});
