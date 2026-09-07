import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ackRequest,
  ApiError,
  eventsUrl,
  grantConsent,
  listAgents,
  listWorks,
  registerAgent,
  resumeWork,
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
      body: JSON.stringify({ with_profile: true }),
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

  it("unwraps registered agents from the server envelope", async () => {
    const items = [{ id: "bank-a" }];
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json({ items })),
    );

    await expect(listAgents("session-1")).resolves.toEqual(items);
  });

  it("returns an accepted registration from a 201 response", async () => {
    const result = { accepted: true, agent: { id: "credit-guard" } };
    const fetchMock = vi.fn().mockResolvedValue(Response.json(result, { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      registerAgent("session-1", "http://localhost:8000/agents/credit-guard"),
    ).resolves.toEqual(result);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/sessions/session-1/registry",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          card_url: "http://localhost:8000/agents/credit-guard",
        }),
      },
    );
  });

  it("returns a rejected registration from a 422 response", async () => {
    const result = {
      accepted: false,
      reason_code: "unlisted_host",
      reason: "인증 기관 목록에 없는 host 다",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(Response.json(result, { status: 422 })),
    );

    await expect(registerAgent("session-1", "https://example.com/agent")).resolves.toEqual(
      result,
    );
  });

  it("acknowledges an agent request with an encoded POST path", async () => {
    const acknowledged = { id: "work/1", status: "confirmed" };
    const fetchMock = vi.fn().mockResolvedValue(Response.json(acknowledged));
    vi.stubGlobal("fetch", fetchMock);

    await expect(ackRequest("session/1", "bank/a", "work/1")).resolves.toEqual(
      acknowledged,
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/sessions/session%2F1/requests/bank%2Fa/work%2F1/ack",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      },
    );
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

  it("sends the workflow choice when granting consent", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({}, { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);

    await grantConsent("session-1", "fraud_emergency", "loan_impersonation");

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/sessions/session-1/consent?workflow_id=fraud_emergency",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ choice: "loan_impersonation" }),
      },
    );
  });

  it("선택지가 없는 workflow 는 choice 를 null 로 보낸다", async () => {
    const fetchMock = vi.fn().mockResolvedValue(Response.json({}, { status: 201 }));
    vi.stubGlobal("fetch", fetchMock);

    await grantConsent("session-1", "fraud_emergency", null);

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/sessions/session-1/consent?workflow_id=fraud_emergency",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ choice: null }),
      },
    );
  });

  it("builds an event stream URL without a query", () => {
    expect(eventsUrl("session-1")).toBe(
      "http://localhost:8000/sessions/session-1/events",
    );
  });

  it("승인 재개는 202 응답을, 거부는 갱신된 Work를 구분해 돌려준다", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json({ started: true, work_id: "work-1" }, { status: 202 }))
      .mockResolvedValueOnce(Response.json({ id: "work-1", status: "failed" }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(resumeWork("session-1", "work-1", true))
      .resolves.toEqual({ started: true, work_id: "work-1" });
    expect(fetchMock).toHaveBeenLastCalledWith(
      "http://localhost:8000/sessions/session-1/works/work-1/resume",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approve: true }),
      },
    );

    await expect(resumeWork("session-1", "work-1", false))
      .resolves.toEqual({ started: false, work: { id: "work-1", status: "failed" } });
  });
});
