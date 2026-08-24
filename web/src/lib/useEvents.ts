"use client";

import { useEffect, useState } from "react";

import { eventsUrl } from "@/lib/api";
import type { AuditEvent } from "@/types/api";

const EVENT_TYPES = [
  "session_started",
  "mydata_received",
  "diagnosed",
  "work_created",
  "work_updated",
  "agent_registered",
  "agent_registration_rejected",
  "routed",
  "consent_granted",
  "consent_revoked",
  "consent_denied",
  "field_blocked",
  "mandate_issued",
  "mandate_revoked",
  "mandate_rejected",
  "delegation_started",
  "delegation_succeeded",
  "delegation_failed",
  "relay_started",
  "deadline_basis_unreadable",
  "flow_failed",
] as const;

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
