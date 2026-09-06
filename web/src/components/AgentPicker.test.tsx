import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import networkFixture from "@/fixtures/network.json";
import type { Network } from "@/types/api";

import AgentPicker from "./AgentPicker";

const network = networkFixture as unknown as Network;

describe("AgentPicker", () => {
  it("등록된 Agent 를 모두 고를 수 있게 보여준다", () => {
    render(<AgentPicker agents={network.agents} selected={[]} onChange={vi.fn()} />);

    for (const agent of network.agents) {
      expect(screen.getByRole("article", { name: agent.name })).toBeInTheDocument();
    }
  });

  it("고르면 선택 목록에 더하고, 다시 누르면 뺀다", () => {
    const onChange = vi.fn();
    const { rerender } = render(
      <AgentPicker agents={network.agents} selected={[]} onChange={onChange} />,
    );

    fireEvent.click(screen.getAllByRole("button", { name: "내 Workspace 에 추가" })[0]);
    expect(onChange).toHaveBeenCalledWith(["bank-a"]);

    rerender(<AgentPicker agents={network.agents} selected={["bank-a"]} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "선택 해제" }));
    expect(onChange).toHaveBeenLastCalledWith([]);
  });

  it("선택은 후보 구성일 뿐이고 전달 범위는 동의가 정한다고 알린다", () => {
    render(<AgentPicker agents={network.agents} selected={[]} onChange={vi.fn()} />);

    expect(
      screen.getByText(/실제 전달 범위는 미리보기에서 동의할 때 확정/),
    ).toBeInTheDocument();
  });

  it("등록된 Agent 가 없으면 등록 안내를 보여준다", () => {
    render(<AgentPicker agents={[]} selected={[]} onChange={vi.fn()} />);

    expect(screen.getByText(/등록된 Agent 가 없습니다/)).toBeInTheDocument();
  });
});
