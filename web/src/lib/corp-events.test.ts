import { describe, expect, it } from "vitest";

import type { AuditEvent, CompanyRequest } from "@/types/api";

import { latestRelatedEventId } from "./corp-events";

function event(id: number, type: string, detail: Record<string, unknown>, workId: string | null = null): AuditEvent {
  return {
    id,
    session_id: "session-1",
    occurred_at: "2026-08-25T14:00:00Z",
    actor: "hub",
    type,
    work_id: workId,
    detail,
  };
}

const request = { work_id: "work-1" } as CompanyRequest;

describe("latestRelatedEventId", () => {
  it("이 기관의 위임 이벤트 중 가장 나중 id 를 돌려준다", () => {
    const events = [
      event(3, "delegation_started", { agent_id: "bank-a" }),
      event(7, "delegation_succeeded", { agent_id: "bank-a" }),
    ];

    expect(latestRelatedEventId(events, "bank-a", [])).toBe(7);
  });

  it("다른 기관의 위임 이벤트는 세지 않는다", () => {
    const events = [event(9, "delegation_started", { agent_id: "bank-b" })];

    expect(latestRelatedEventId(events, "bank-a", [])).toBe(0);
  });

  it("이 목록에 있는 Work 의 갱신만 센다", () => {
    const events = [
      event(4, "work_updated", {}, "work-1"),
      event(8, "work_updated", {}, "work-9"),
    ];

    expect(latestRelatedEventId(events, "bank-a", [request])).toBe(4);
  });

  it("기관이 선택되지 않았으면 위임 이벤트를 세지 않는다", () => {
    const events = [event(5, "delegation_started", {})];

    expect(latestRelatedEventId(events, null, [])).toBe(0);
  });
});
