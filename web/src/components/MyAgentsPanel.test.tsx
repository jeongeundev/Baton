import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import networkFixture from "@/fixtures/network.json";
import type { Network } from "@/types/api";

import MyAgentsPanel from "./MyAgentsPanel";

const network = networkFixture as unknown as Network;

describe("MyAgentsPanel", () => {
  it("고른 Agent 를 이름으로 보여준다", () => {
    render(
      <MyAgentsPanel agents={network.agents} selected={["bank-a", "bank-b"]} locked={false} onRemove={vi.fn()} />,
    );

    expect(screen.getByText(network.agents[0].name)).toBeInTheDocument();
    expect(screen.getByText(network.agents[1].name)).toBeInTheDocument();
  });

  it("아직 고르지 않았으면 그렇게 말한다", () => {
    render(<MyAgentsPanel agents={network.agents} selected={[]} locked={false} onRemove={vi.fn()} />);

    expect(screen.getByText(/아직 고른 Agent 가 없습니다/)).toBeInTheDocument();
  });

  it("빼기를 누르면 그 Agent 를 알린다", () => {
    const onRemove = vi.fn();
    render(
      <MyAgentsPanel agents={network.agents} selected={["bank-a"]} locked={false} onRemove={onRemove} />,
    );

    fireEvent.click(screen.getByRole("button", { name: `${network.agents[0].name} 선택 해제` }));
    expect(onRemove).toHaveBeenCalledWith("bank-a");
  });

  it("동의한 뒤에는 뺄 수 없고 확정됐다고 알린다", () => {
    render(
      <MyAgentsPanel agents={network.agents} selected={["bank-a"]} locked onRemove={vi.fn()} />,
    );

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.getByText(/동의로 확정/)).toBeInTheDocument();
  });
});
