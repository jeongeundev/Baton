import { describe, expect, it } from "vitest";

import journeyFixture from "@/fixtures/events.json";
import requestsFixture from "@/fixtures/requests.json";
import type { AuditEvent, CompanyRequest } from "@/types/api";

import { latestRelatedEventId } from "./corp-events";

// step 0 이 서버에서 캡처한 감사 이벤트와 은행A 요청함이다
const journey = journeyFixture as unknown as AuditEvent[];
const [request] = requestsFixture.items as unknown as CompanyRequest[];
const started = journey.find((event) => event.type === "delegation_started")!;
const workUpdated = journey.find(
  (event) => event.type === "work_updated" && event.work_id === request.work_id,
)!;

// id 만 바꿔 순서를 만든다 — 봉투와 detail 의 키는 서버가 보낸 그대로다
const withId = (event: AuditEvent, id: number): AuditEvent => ({ ...event, id });

describe("latestRelatedEventId", () => {
  it("이 기관의 위임 이벤트 중 가장 나중 id 를 돌려준다", () => {
    const events = [withId(started, 3), withId(started, 7)];

    expect(latestRelatedEventId(events, "bank-a", [])).toBe(7);
  });

  it("다른 기관의 위임 이벤트는 세지 않는다", () => {
    const events = [withId(started, 9)];

    expect(latestRelatedEventId(events, "bank-b", [])).toBe(0);
  });

  it("이 목록에 있는 Work 의 갱신만 센다", () => {
    const other = journey.find(
      (event) => event.type === "work_updated" && event.work_id !== request.work_id,
    )!;
    const events = [withId(workUpdated, 4), withId(other, 8)];

    expect(latestRelatedEventId(events, "bank-a", [request])).toBe(4);
  });

  it("기관이 선택되지 않았으면 위임 이벤트를 세지 않는다", () => {
    const events = [withId(started, 5)];

    expect(latestRelatedEventId(events, null, [])).toBe(0);
  });
});
