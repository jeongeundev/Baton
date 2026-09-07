import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import threadFixture from "@/fixtures/consult-thread.json";
import turnFixture from "@/fixtures/consult-turn.json";
import type { ConsultState, ConsultTurnResult } from "@/types/api";

import ConsultTurnView from "./ConsultTurnView";

const first = (turnFixture as unknown as ConsultTurnResult).turn;
const followup = (threadFixture as unknown as ConsultState).turns[1];

describe("ConsultTurnView", () => {
  it("사용자의 말과, 허브가 그것을 나눈 결과를 함께 보여준다", () => {
    render(<ConsultTurnView turn={first} />);

    expect(screen.getByText(first.message)).toBeInTheDocument();
    expect(screen.getByText(first.plan.goal)).toBeInTheDocument();
    expect(screen.getByText(first.plan.reason)).toBeInTheDocument();
  });

  it("어떤 조건으로 어디에 보냈는지 밝힌다", () => {
    render(<ConsultTurnView turn={first} />);

    expect(screen.getByText(/연회비 상한 30,000원 이하/)).toBeInTheDocument();
    expect(screen.getByText(/보낸 곳 · A카드, B카드/)).toBeInTheDocument();
  });

  it("고른 기관 수만큼 응답 카드를 나란히 둔다", () => {
    render(<ConsultTurnView turn={first} />);

    for (const response of first.responses) {
      expect(screen.getByRole("article", { name: `${response.name} 응답` })).toBeInTheDocument();
    }
  });

  // 회사마다 취급 상품이 달라 결과가 갈리는 것이 이 화면의 핵심 장면이다
  it("조건이 바뀐 후속 턴에서는 회사마다 다른 답이 보인다", () => {
    render(<ConsultTurnView turn={followup} />);

    expect(screen.getAllByText(/대한항공 마일리지/).length).toBeGreaterThan(0);
    expect(screen.getByText(/취급하지 않는다/)).toBeInTheDocument();
  });

  it("종합은 각 금융사 응답에서 왔음을 밝힌다", () => {
    render(<ConsultTurnView turn={first} />);

    expect(screen.getByText("Baton 종합")).toBeInTheDocument();
    expect(screen.getByText(first.comparison as string)).toBeInTheDocument();
    expect(
      screen.getByText("각 금융사 AI 가 반환한 결과만 근거로 정리했습니다."),
    ).toBeInTheDocument();
  });

  it("비교만 한 턴에서는 다시 묻지 않았음을 밝힌다", () => {
    render(
      <ConsultTurnView
        turn={{ ...first, plan: { ...first.plan, action: "compare", selected: [] } }}
      />,
    );

    expect(screen.getByText(/기관에 다시 묻지 않았습니다/)).toBeInTheDocument();
  });

  it("보내지 않은 기관이 있으면 그 사실도 남긴다", () => {
    render(
      <ConsultTurnView
        turn={{
          ...first,
          plan: {
            ...first.plan,
            not_selected: [{ agent_id: "card-b", name: "B카드 상담 AI", institution: "B카드" }],
          },
        }}
      />,
    );

    expect(screen.getByText(/보내지 않은 곳 · B카드/)).toBeInTheDocument();
  });
});
