import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import networkFixture from "@/fixtures/network.json";
import type { Network } from "@/types/api";

import AgentCard from "./AgentCard";

const network = networkFixture as unknown as Network;
const bankA = network.agents[0];

describe("AgentCard", () => {
  it("Agent 의 이름과 광고한 능력을 보여준다", () => {
    render(<AgentCard agent={bankA} />);

    expect(screen.getByText(bankA.name)).toBeInTheDocument();
    for (const capability of bankA.capabilities) {
      expect(screen.getByText(capability.name)).toBeInTheDocument();
    }
  });

  it("토글을 주지 않으면 버튼이 없다 — 디렉토리는 읽기 전용이다", () => {
    render(<AgentCard agent={bankA} />);

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("선택 여부에 따라 버튼 문구가 갈리고 토글을 알린다", () => {
    const onToggle = vi.fn();
    const { rerender } = render(<AgentCard agent={bankA} selected={false} onToggle={onToggle} />);

    fireEvent.click(screen.getByRole("button", { name: "내 Workspace 에 추가" }));
    expect(onToggle).toHaveBeenCalledWith(bankA.id);

    rerender(<AgentCard agent={bankA} selected onToggle={onToggle} />);
    expect(screen.getByRole("button", { name: "선택 해제" })).toBeInTheDocument();
  });

  it("이 세션에서 등록한 Agent 는 출처를 표시한다", () => {
    render(<AgentCard agent={{ ...bankA, registered_by: "corp" }} />);

    expect(screen.getByText("이 세션에서 등록")).toBeInTheDocument();
  });
});
