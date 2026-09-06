import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import diagnosisFixture from "@/fixtures/diagnosis.json";
import networkFixture from "@/fixtures/network.json";
import type { DiagnosisResponse, Network } from "@/types/api";

import CollaborationCatalog from "./CollaborationCatalog";

const network = networkFixture as unknown as Network;
const diagnosis = diagnosisFixture as unknown as DiagnosisResponse;

const TRANSFER = "자동이체 출금계좌 이동";

function renderCatalog(selected: string[], onPreview = vi.fn()) {
  render(
    <CollaborationCatalog
      workflows={network.workflows}
      cards={diagnosis.cards}
      selected={selected}
      onPreview={onPreview}
    />,
  );
  return onPreview;
}

describe("CollaborationCatalog", () => {
  it("업무 제목보다 Agent 와 역할 체인을 먼저 보여준다", () => {
    renderCatalog(["bank-a", "bank-b"]);
    const card = screen.getByRole("article", { name: TRANSFER });
    const text = card.textContent ?? "";

    // 고정된 업무 카탈로그가 아니라 "내 Agent 조합"이 주인공이다
    expect(text.indexOf("은행A")).toBeGreaterThanOrEqual(0);
    expect(text.indexOf("은행A")).toBeLessThan(text.indexOf(TRANSFER));
  });

  it("역할을 맡은 Agent 와 handoff 를 체인으로 보여준다", () => {
    renderCatalog(["bank-a", "bank-b"]);
    const chain = within(screen.getByRole("article", { name: TRANSFER })).getByRole("list", {
      name: "Agent 와 역할",
    });

    expect(within(chain).getByText("자동이체 출금계좌 해지")).toBeInTheDocument();
    expect(within(chain).getByText("자동이체 출금계좌 등록")).toBeInTheDocument();
    expect(within(chain).getByText(/앞 Agent 의 접수를 근거로/)).toBeInTheDocument();
  });

  it("고른 조합이 모든 역할을 채우면 미리보기로 넘어갈 수 있다", () => {
    const onPreview = renderCatalog(["bank-a", "bank-b"]);
    const card = screen.getByRole("article", { name: TRANSFER });

    fireEvent.click(within(card).getByRole("button", { name: "협업 미리보기" }));
    expect(onPreview).toHaveBeenCalledWith("account_transfer");
  });

  it("빠진 역할이 있으면 어느 Agent 를 더해야 하는지 이름으로 말한다", () => {
    renderCatalog(["bank-a"]);
    const card = screen.getByRole("article", { name: TRANSFER });

    expect(within(card).getByText(/자동이체 출금계좌 등록/)).toBeInTheDocument();
    expect(within(card).getByText(/은행B/)).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "협업 미리보기" })).not.toBeInTheDocument();
  });

  it("아무도 맡을 수 없는 역할은 등록된 Agent 가 없다고 말한다", () => {
    renderCatalog(["bank-a", "bank-b", "fss-relief"]);
    const card = screen.getByRole("article", { name: "보이스피싱 긴급 대응" });

    expect(within(card).getByText(/등록된 Agent 가 없습니다/)).toBeInTheDocument();
  });

  it("Agent 를 고르기 전에는 고르라고 안내한다", () => {
    renderCatalog([]);

    expect(screen.getByText(/Agent 를 고르면/)).toBeInTheDocument();
  });

  it("진단에 없는 협업은 지금 해당하지 않는다고 표시한다", () => {
    render(
      <CollaborationCatalog
        workflows={network.workflows}
        cards={[]}
        selected={["bank-a", "bank-b"]}
        onPreview={vi.fn()}
      />,
    );
    const card = screen.getByRole("article", { name: TRANSFER });

    expect(within(card).getByText(/지금 이 계좌에서는 해당하는 건이 없습니다/)).toBeInTheDocument();
    expect(within(card).queryByRole("button", { name: "협업 미리보기" })).not.toBeInTheDocument();
  });
});
