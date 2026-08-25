import { describe, expect, it } from "vitest";

import { readNumber, readString } from "./detail";

describe("감사·Work detail 리더", () => {
  it("문자열이 아니거나 비어 있으면 null을 준다", () => {
    expect(readString({ receipt_number: "BA-001" }, "receipt_number")).toBe("BA-001");
    expect(readString({ receipt_number: "" }, "receipt_number")).toBeNull();
    expect(readString({ receipt_number: 1 }, "receipt_number")).toBeNull();
    expect(readString({}, "receipt_number")).toBeNull();
  });

  it("숫자가 아니면 null을 준다", () => {
    expect(readNumber({ wave: 0 }, "wave")).toBe(0);
    expect(readNumber({ wave: "0" }, "wave")).toBeNull();
    expect(readNumber({}, "wave")).toBeNull();
  });
});
