import { describe, expect, it } from "vitest";

import journeyFixture from "@/fixtures/events.json";
import type { AuditEvent } from "@/types/api";

import { actorLabel, agentName, EVENT_TYPES, eventLabel } from "./event-labels";

// 이벤트 봉투는 step 0 이 서버에서 캡처한 것을 쓰고 타입만 바꾼다
const journey = journeyFixture as unknown as AuditEvent[];
const event = (type: string): AuditEvent => ({ ...journey[0], type });

describe("감사 이벤트 라벨", () => {
  it("알려진 값은 한국어로, 새 값은 원문 그대로 표시한다", () => {
    expect(eventLabel(event("relay_started"))).toBe("접수번호 중계(바통)");
    expect(eventLabel(event("new_audit_evidence"))).toBe("new_audit_evidence");
    expect(agentName("bank-a")).toBe("은행A");
    expect(agentName("new-agent")).toBe("new-agent");
    expect(actorLabel("agent:bank-b")).toBe("은행B");
  });

  it("구독하는 이벤트 타입은 모두 라벨을 가진다 — 목록이 갈라지지 않는다", () => {
    expect(EVENT_TYPES).toContain("mandate_revoked");
    for (const type of EVENT_TYPES) expect(eventLabel(event(type))).not.toBe(type);
  });
});
