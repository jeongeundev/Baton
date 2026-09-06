import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import journeyFixture from "@/fixtures/events.json";
import transferFixture from "@/fixtures/transfer-events.json";
import type { AuditEvent } from "@/types/api";

import AgentConversation from "./AgentConversation";

// 실제 여정에서 캡처한 감사 이벤트다 — 대화가 말할 사실은 전부 여기서 나온다
const journey = journeyFixture as unknown as AuditEvent[];
const transfer = transferFixture as unknown as AuditEvent[];

function upTo(events: AuditEvent[], type: string): AuditEvent[] {
  const index = events.findIndex((event) => event.type === type);
  return events.slice(0, index + 1);
}

describe("AgentConversation", () => {
  it("위임 전에는 기다리는 중임을 알린다", () => {
    render(<AgentConversation events={[]} />);
    expect(screen.getByText(/아직 오간 요청이 없습니다/)).toBeInTheDocument();
  });

  it("허브가 기관에 요청한 것을 기관명·업무·선별 이유와 함께 보여준다", () => {
    render(<AgentConversation events={upTo(transfer, "delegation_started")} />);

    const turn = screen.getByRole("listitem");
    expect(turn).toHaveTextContent("은행A");
    expect(turn).toHaveTextContent("자동이체 출금계좌 해지");
    // 왜 이 기관인지가 화면에 남아야 "아무 데나 보낸 게 아니다"가 증명된다
    expect(turn).toHaveTextContent(/자동이체가 등록된 출금계좌를 관리하는 은행이다/);
  });

  it("기관의 응답을 접수번호와 함께 보여준다", () => {
    render(<AgentConversation events={upTo(transfer, "delegation_succeeded")} />);
    expect(screen.getByText(/BANKA-/)).toBeInTheDocument();
  });

  it("기관이 다른 기관에게 직접 넘긴 것을 넘긴 항목과 함께 보여준다", () => {
    render(<AgentConversation events={transfer} />);

    const relay = screen.getByLabelText("기관 간 전달");
    expect(relay).toHaveTextContent("은행A");
    expect(relay).toHaveTextContent("은행B");
    expect(relay).toHaveTextContent(/requester_receipt_number/);
  });

  it("동의 범위 밖이라 넘기지 않은 항목을 밝힌다", () => {
    render(<AgentConversation events={journey} />);
    expect(screen.getAllByText(/넘기지 않은 항목/).length).toBeGreaterThan(0);
  });

  it("기관이 추가 정보를 요구하면 그 요구를 보여준다", () => {
    render(<AgentConversation events={upTo(journey, "input_requested")} />);
    expect(screen.getByText(/추가로 필요하다고 알려왔습니다/)).toBeInTheDocument();
  });
});
