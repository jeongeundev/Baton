"use client";

import { useEffect, useState } from "react";

import { eventsUrl } from "@/lib/api";
import { EVENT_TYPES } from "@/lib/event-labels";
import type { AuditEvent } from "@/types/api";

export function useEvents(sessionId: string): { events: AuditEvent[]; connected: boolean } {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    setEvents([]);
    setConnected(false);
    if (typeof EventSource === "undefined") return;
    const source = new EventSource(eventsUrl(sessionId));
    const receive = (message: Event) => {
      const event = JSON.parse((message as MessageEvent<string>).data) as AuditEvent;
      setEvents((current) => {
        if (current.some((item) => item.id === event.id)) return current;
        return [...current, event].sort((left, right) => left.id - right.id);
      });
    };

    source.addEventListener("open", () => setConnected(true));
    source.addEventListener("error", () => setConnected(false));
    for (const type of EVENT_TYPES) source.addEventListener(type, receive);

    return () => {
      source.close();
    };
  }, [sessionId]);

  return { events, connected };
}
