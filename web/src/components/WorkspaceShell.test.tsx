import { describe, expect, it } from "vitest";

import { STAGES, furthestStage } from "./WorkspaceShell";

// 서버가 아는 진행까지만 단계를 연다 — Agent 를 골랐다는 사실만으로 앞서 가면, 동의하지 않은
// 협업의 승인 화면이 주소로 열린다.
describe("열려 있는 단계", () => {
  const none = { agents: [], selectedWorkflowId: null, dispatched: false, finished: false };

  it("아무것도 안 했으면 첫 단계뿐이다", () => {
    expect(furthestStage(none)).toBe(0);
  });

  it("Agent 를 고르면 가능한 협업까지 열린다", () => {
    expect(furthestStage({ ...none, agents: ["bank-a"] })).toBe(1);
  });

  // 고른 것은 화면 상태지만 동의는 서버 기록이다 — 승인 화면은 고른 협업이 있어야 열린다
  it("협업을 고르면 승인까지 열린다", () => {
    expect(furthestStage({ ...none, agents: ["bank-a"], selectedWorkflowId: "account_transfer" })).toBe(2);
  });

  it("위임이 시작되면 실행까지 열린다", () => {
    expect(furthestStage({ ...none, selectedWorkflowId: "account_transfer", dispatched: true })).toBe(3);
  });

  it("끝나면 결과까지 열린다", () => {
    expect(furthestStage({ ...none, selectedWorkflowId: "account_transfer", dispatched: true, finished: true })).toBe(4);
  });

  it("단계 슬러그는 주소가 된다", () => {
    expect(STAGES.map((stage) => stage.slug)).toEqual([
      "diagnosis", "works", "consent", "run", "result",
    ]);
  });
});
