import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  eventsUrl,
  grantConsent,
  listWorks,
  startDispatch,
  startSession,
} from "./api";

describe("API client", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("starts a session with POST and returns the server response", async () => {
    const started = {
      session_id: "session-1",
      profile: null,
      demo_notice: "데모 서비스 — 실제 피해 시 112·1332",
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(started), {
        status: 201,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(startSession()).resolves.toEqual(started);
    expect(fetchMock).toHaveBeenCalledWith("http://localhost:8000/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
  });

  it("unwraps work items from the server envelope", async () => {
    const items = [{ id: "work-1" }];
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json({ items })),
    );

    await expect(listWorks("session-1")).resolves.toEqual(items);
  });

  it("normalizes a server error as ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        Response.json(
          { code: "no_consent", reason: "착수 동의가 없다" },
          { status: 409 },
        ),
      ),
    );

    const error = await startDispatch("session-1").catch((caught: unknown) => caught);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 409,
      code: "no_consent",
      reason: "착수 동의가 없다",
    });
  });

  it("sends the selected fraud type when granting consent", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({}, { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);

    await grantConsent("session-1", "loan_impersonation");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/sessions/session-1/consent",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ fraud_type: "loan_impersonation" }),
      },
    );
  });

  it("builds an event stream URL without a query", () => {
    expect(eventsUrl("session-1")).toBe(
      "http://localhost:8000/sessions/session-1/events",
    );
  });
});
