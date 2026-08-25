import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { AuditEvent } from "@/types/api";

import { ActivityPanel } from "./ActivityPanel";

function event(id: number, type: string, detail: Record<string, unknown>, workId = `work-${id}`): AuditEvent {
  return {
    id,
    session_id: "session-1",
    occurred_at: `2026-08-25T14:02:0${id}`,
    actor: "hub",
    type,
    work_id: workId,
    detail,
  };
}

function panel(events: AuditEvent[]) {
  return render(<ActivityPanel sessionId="session-1" events={events} connected />);
}

describe("ActivityPanel", () => {
  it("기관 위임의 시작과 서버가 확정한 완료 결과를 표시한다", () => {
    panel([
      event(1, "delegation_started", { agent_id: "bank-a", wave: 0, skill_id: "relief" }, "work-1"),
      event(2, "delegation_succeeded", { agent_id: "bank-a", elapsed_ms: 2345, receipt_number: "BA-2026-001" }, "work-1"),
    ]);

    expect(screen.getAllByText("은행A").length).toBeGreaterThan(0);
    expect(screen.getByText("웨이브 0")).toBeVisible();
    expect(screen.getByText("2.3초")).toBeVisible();
    expect(screen.getByText("BA-2026-001")).toBeVisible();
  });

  it("알 수 없는 타입도 타임라인에 남긴다", () => {
    panel([event(3, "new_audit_evidence", { note: "새 증거" })]);

    expect(screen.getAllByText("new_audit_evidence")).toHaveLength(1);
  });

  it("위임 실패 코드와 메시지를 숨기지 않는다", () => {
    panel([event(4, "delegation_failed", {
      agent_id: "bank-b", code: "relay_source_failed", message: "은행A 접수번호가 없습니다",
    })]);

    expect(screen.getByText("relay_source_failed")).toBeVisible();
    expect(screen.getByText("은행A 접수번호가 없습니다")).toBeVisible();
  });

  it("서버가 실제로 보내는 detail 키만 읽는다", () => {
    panel([
      event(5, "field_blocked", { agent_id: "bank-b", blocked_fields: ["holder.email", "holder.phone"] }),
      event(6, "routed", { situation: "fraud_emergency", selected: [{ agent_id: "bank-a" }], skipped: [{ agent_id: "credit-guard" }, { agent_id: "bank-b" }] }),
    ]);

    expect(screen.getByText("holder.email, holder.phone")).toBeVisible();
    expect(screen.getByText("선별 1 · 제외 2")).toBeVisible();
  });

  it("첫 기관이라도 중계가 있으면 바통 장면을 그리고 출발지를 지어내지 않는다", () => {
    panel([
      event(7, "relay_started", { from: "bank-a", to: "fss-relief", receipt_number: "BA-2026-001" }, "work-7"),
      event(8, "delegation_started", { agent_id: "fss-relief", wave: 1 }, "work-7"),
    ]);

    expect(screen.getByText("은행A → 금감원 피해구제 접수번호 중계")).toBeVisible();
  });

  it("출발지가 없는 중계 이벤트로는 바통 장면을 만들지 않는다", () => {
    panel([
      event(7, "relay_started", { to: "fss-relief", receipt_number: "BA-2026-001" }, "work-7"),
      event(8, "delegation_started", { agent_id: "fss-relief", wave: 1 }, "work-7"),
    ]);

    expect(screen.queryByText(/접수번호 중계$/)).not.toBeInTheDocument();
  });
});
