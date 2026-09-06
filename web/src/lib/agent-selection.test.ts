import { beforeEach, describe, expect, it } from "vitest";

import { loadSelection, saveSelection } from "./agent-selection";

describe("agent selection", () => {
  beforeEach(() => localStorage.clear());

  it("세션별로 선택한 Agent 를 저장하고 되돌려준다", () => {
    saveSelection("session-1", ["bank-a", "bank-b"]);

    expect(loadSelection("session-1")).toEqual(["bank-a", "bank-b"]);
  });

  it("다른 세션의 선택을 섞지 않는다", () => {
    saveSelection("session-1", ["bank-a"]);

    expect(loadSelection("session-2")).toEqual([]);
  });

  it("저장한 적이 없으면 빈 목록이다 — 선택 없이 시작한다", () => {
    expect(loadSelection("session-1")).toEqual([]);
  });

  it("망가진 값이 남아 있어도 빈 목록으로 읽는다", () => {
    localStorage.setItem("baton.agents.session-1", "{not json");

    expect(loadSelection("session-1")).toEqual([]);
  });

  it("문자열이 아닌 항목은 버린다", () => {
    localStorage.setItem("baton.agents.session-1", JSON.stringify(["bank-a", 7, null]));

    expect(loadSelection("session-1")).toEqual(["bank-a"]);
  });
});
