import { afterEach, describe, expect, it, vi } from "vitest";

import { remainingLabel } from "./due-date";

describe("remainingLabel", () => {
  afterEach(() => vi.useRealTimers());

  it("남은 일수를 D-n으로, 당일을 D-Day로, 지난 날을 D+n으로 적는다", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 7, 25, 12));

    expect(remainingLabel("2026-08-28")).toBe("D-3");
    expect(remainingLabel("2026-08-25")).toBe("D-Day");
    expect(remainingLabel("2026-08-23")).toBe("D+2");
  });
});
