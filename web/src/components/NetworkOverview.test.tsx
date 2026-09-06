import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import networkFixture from "@/fixtures/network.json";
import networkAfterFixture from "@/fixtures/network-after-registration.json";
import type { Network } from "@/types/api";

import NetworkOverview from "./NetworkOverview";

// 서버가 캡처한 네트워크 응답이다 — 등록 전(seed 3곳)과 명의보호 등록 후
const network = networkFixture as unknown as Network;
const afterRegistration = networkAfterFixture as unknown as Network;

describe("네트워크 개요", () => {
  it("등록된 기관과 그 기관이 광고한 능력을 보여준다", () => {
    render(<NetworkOverview network={network} />);

    const bankA = screen.getByRole("article", { name: "은행A (주거래·송금 은행)" });
    expect(within(bankA).getByText("자동이체 출금계좌 해지")).toBeInTheDocument();
    expect(within(bankA).getByText("피해구제 신청 접수")).toBeInTheDocument();
  });

  it("성립하는 업무는 참여 기관을 순서대로 보여준다", () => {
    render(<NetworkOverview network={network} />);

    const transfer = screen.getByRole("article", { name: "자동이체 출금계좌 이동" });
    expect(within(transfer).getByText("실행 가능")).toBeInTheDocument();
    // 카드 이름 그대로 — 화면이 기관명을 줄여 쓰지 않는다
    expect(within(transfer).getByText("은행A (주거래·송금 은행)")).toBeInTheDocument();
    expect(within(transfer).getByText("은행B (입금·사기이용계좌 은행)")).toBeInTheDocument();
  });

  it("능력이 비어 있으면 그 사실과 빈 자리를 지목한다", () => {
    render(<NetworkOverview network={network} />);

    const fraud = screen.getByRole("article", { name: "보이스피싱 긴급 대응" });
    expect(within(fraud).getByText("실행 불가")).toBeInTheDocument();
    expect(within(fraud).getByText("명의도용 차단 등록")).toBeInTheDocument();
    expect(
      within(fraud).getByText("이 역할을 맡도록 등록된 Agent 가 없습니다"),
    ).toBeInTheDocument();
  });

  it("기관이 등록되면 빈 자리가 채워지고 업무가 성립한다", () => {
    render(<NetworkOverview network={afterRegistration} />);

    const fraud = screen.getByRole("article", { name: "보이스피싱 긴급 대응" });
    expect(within(fraud).getByText("실행 가능")).toBeInTheDocument();
    expect(within(fraud).queryByText(/등록된 Agent 가 없습니다/)).toBeNull();
  });

  it("빈 자리를 채우러 갈 경로를 준다", () => {
    render(<NetworkOverview network={network} />);

    expect(screen.getByRole("link", { name: /기관으로 Agent 등록하기/ })).toHaveAttribute(
      "href",
      "/corp",
    );
  });
});
