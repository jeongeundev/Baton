import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import journeyFixture from "@/fixtures/events.json";
import type { AuditEvent } from "@/types/api";

import { useEvents } from "./useEvents";

// 스트림이 싣는 것은 step 0 이 캡처한 감사 이벤트와 같은 모양이다
const journey = journeyFixture as unknown as AuditEvent[];

class FakeEventSource {
  static instances: FakeEventSource[] = [];

  readonly url: string;
  readonly close = vi.fn();
  private listeners = new Map<string, Array<(event: MessageEvent<string>) => void>>();

  constructor(url: string | URL) {
    this.url = String(url);
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: EventListenerOrEventListenerObject) {
    const handler = listener as (event: MessageEvent<string>) => void;
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), handler]);
  }

  emit(type: string, event?: AuditEvent) {
    const message = new MessageEvent("message", { data: event ? JSON.stringify(event) : "" });
    for (const listener of this.listeners.get(type) ?? []) listener(message);
  }
}

function auditEvent(id: number, type = "routed"): AuditEvent {
  return { ...journey.find((event) => event.type === type)!, id };
}

describe("useEvents", () => {
  beforeEach(() => {
    FakeEventSource.instances = [];
    vi.stubGlobal("EventSource", FakeEventSource);
  });

  afterEach(() => vi.unstubAllGlobals());

  it("감사 이벤트를 id 순으로 중복 없이 모으고 연결을 닫는다", () => {
    const { result, unmount } = renderHook(() => useEvents("session-1"));
    const source = FakeEventSource.instances[0];

    expect(source.url).toBe("http://localhost:8000/sessions/session-1/events");
    expect(source.url).not.toContain("since_id");

    act(() => {
      source.emit("routed", auditEvent(2));
      source.emit("routed", auditEvent(1));
      source.emit("routed", auditEvent(2));
      source.emit("open");
    });

    expect(result.current.events.map((event) => event.id)).toEqual([1, 2]);
    expect(result.current.connected).toBe(true);

    unmount();
    expect(source.close).toHaveBeenCalledOnce();
  });
});
