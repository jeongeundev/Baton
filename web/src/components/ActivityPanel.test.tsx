import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { AuditEvent } from "@/types/api";

import { ActivityPanel } from "./ActivityPanel";

class FakeEventSource {
  static instance: FakeEventSource;
  private listeners = new Map<string, Array<(event: MessageEvent<string>) => void>>();

  constructor(url: string | URL) {
    void url;
    FakeEventSource.instance = this;
  }

  addEventListener(type: string, listener: EventListenerOrEventListenerObject) {
    const handler = listener as (event: MessageEvent<string>) => void;
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), handler]);
  }

  close() {}

  emit(listenerType: string, event: AuditEvent) {
    const message = new MessageEvent("message", { data: JSON.stringify(event) });
    for (const listener of this.listeners.get(listenerType) ?? []) listener(message);
  }
}

function event(id: number, type: string, detail: Record<string, unknown>): AuditEvent {
  return {
    id,
    session_id: "session-1",
    occurred_at: `2026-08-25T14:02:0${id}`,
    actor: "hub",
    type,
    work_id: `work-${id}`,
    detail,
  };
}

describe("ActivityPanel", () => {
  beforeEach(() => vi.stubGlobal("EventSource", FakeEventSource));
  afterEach(() => vi.unstubAllGlobals());

  it("기관 위임의 시작과 서버가 확정한 완료 결과를 표시한다", () => {
    render(<ActivityPanel sessionId="session-1" />);

    act(() => {
      FakeEventSource.instance.emit("delegation_started", event(1, "delegation_started", {
        agent_id: "bank-a", wave: 0, skill_id: "relief",
      }));
      FakeEventSource.instance.emit("delegation_succeeded", {
        ...event(2, "delegation_succeeded", {
          agent_id: "bank-a", elapsed_ms: 2345, receipt_number: "BA-2026-001",
        }),
        work_id: "work-1",
      });
    });

    expect(screen.getAllByText("은행A").length).toBeGreaterThan(0);
    expect(screen.getByText("웨이브 0")).toBeVisible();
    expect(screen.getByText("2.3초")).toBeVisible();
    expect(screen.getByText("BA-2026-001")).toBeVisible();
  });

  it("중복 이벤트는 한 번만 보이고 알 수 없는 타입도 남긴다", () => {
    render(<ActivityPanel sessionId="session-1" />);
    const unknown = event(3, "new_audit_evidence", { note: "새 증거" });

    act(() => {
      FakeEventSource.instance.emit("routed", unknown);
      FakeEventSource.instance.emit("routed", unknown);
    });

    expect(screen.getAllByText("new_audit_evidence")).toHaveLength(1);
  });

  it("위임 실패 코드와 메시지를 숨기지 않는다", () => {
    render(<ActivityPanel sessionId="session-1" />);

    act(() => {
      FakeEventSource.instance.emit("delegation_failed", event(4, "delegation_failed", {
        agent_id: "bank-b",
        code: "relay_source_failed",
        message: "은행A 접수번호가 없습니다",
      }));
    });

    expect(screen.getByText("relay_source_failed")).toBeVisible();
    expect(screen.getByText("은행A 접수번호가 없습니다")).toBeVisible();
  });
});
