import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import advisorsFixture from "@/fixtures/consult-advisors.json";
import type { ConsultAdvisor } from "@/types/api";

import AdvisorPicker from "./AdvisorPicker";

const advisors = (advisorsFixture as { items: ConsultAdvisor[] }).items;

describe("AdvisorPicker", () => {
  it("각 AI 가 받는 정보와 실행 가능 여부를 함께 보여준다", () => {
    render(<AdvisorPicker advisors={advisors} selected={[]} onChange={vi.fn()} />);

    expect(screen.getByText(advisors[0].name)).toBeInTheDocument();
    // 상담만 가능한 AI 를 업무 Agent 처럼 보이게 하지 않는다
    expect(screen.getAllByText("상담 AI")).toHaveLength(advisors.length);
    expect(screen.getAllByText(/받는 정보 ·/)[0]).toHaveTextContent("목적");
  });

  it("고른 곳만 눌린 상태로 두고 토글을 알린다", () => {
    const onChange = vi.fn();
    render(
      <AdvisorPicker advisors={advisors} selected={[advisors[0].agent_id]} onChange={onChange} />,
    );

    const [first, second] = screen.getAllByRole("button");
    expect(first).toHaveAttribute("aria-pressed", "true");
    expect(second).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(second);
    expect(onChange).toHaveBeenCalledWith([advisors[0].agent_id, advisors[1].agent_id]);

    fireEvent.click(first);
    expect(onChange).toHaveBeenCalledWith([]);
  });

  // 등록이 곧 참여다 — 비어 있는 자리를 채우는 길을 화면이 알려준다
  it("아직 붙지 않은 금융사는 등록으로 안내한다", () => {
    render(<AdvisorPicker advisors={advisors} selected={[]} onChange={vi.fn()} />);

    expect(screen.getByText(/기관 콘솔에서 그 회사의 AI 를 등록/)).toBeInTheDocument();
  });

  it("등록된 상담 AI 가 없으면 그 사실을 알린다", () => {
    render(<AdvisorPicker advisors={[]} selected={[]} onChange={vi.fn()} />);

    expect(screen.getByText("등록된 상담 AI 가 없습니다.")).toBeInTheDocument();
  });
});
