import { beforeEach, describe, expect, it } from "vitest";

import { clearSessionId, loadSessionId, saveSessionId } from "./session-storage";

describe("session storage", () => {
  beforeEach(() => localStorage.clear());

  it("공유 세션 키로 저장하고 불러오고 지운다", () => {
    saveSessionId("session-1");
    expect(loadSessionId()).toBe("session-1");

    clearSessionId();
    expect(loadSessionId()).toBeNull();
  });
});
