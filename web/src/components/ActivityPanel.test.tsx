import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import journeyFixture from "@/fixtures/events.json";
import { readString } from "@/lib/detail";
import { EVENT_TYPES } from "@/lib/event-labels";
import type { AuditEvent } from "@/types/api";

import { ActivityPanel } from "./ActivityPanel";

// step 0 이 실제 심사자 여정에서 캡처한 감사 이벤트 전량이다 — 이벤트 타입과 detail 키의 사실은 이 파일에 있다
const journey = journeyFixture as unknown as AuditEvent[];

function upToFirst(type: string): AuditEvent[] {
  const index = journey.findIndex((event) => event.type === type);
  return journey.slice(0, index + 1);
}

// 여정에 없는 분기(실패·미지의 타입·출발지 없는 중계)만 만든다 — 봉투는 실제 이벤트에서 파생시킨다
function event(id: number, type: string, detail: Record<string, unknown>, workId = `work-${id}`): AuditEvent {
  return { ...journey[0], id, type, work_id: workId, detail };
}

function taskIdOf(type: string): string {
  const found = journey.find((item) => item.type === type)?.detail.a2a_task_id;
  if (typeof found !== "string") throw new Error(`a2a_task_id 가 없다: ${type}`);
  return found;
}

function panel(events: AuditEvent[]) {
  return render(<ActivityPanel sessionId="session-1" events={events} connected />);
}

function progress() {
  return screen.getByRole("region", { name: "기관별 진행" });
}

function row(agent: string): HTMLElement {
  const found = within(progress()).getByText(agent).closest("div");
  if (found === null) throw new Error(`진행 행을 찾지 못했다: ${agent}`);
  return found;
}

describe("ActivityPanel", () => {
  it("여정에 실제로 도착한 이벤트 타입을 하나도 빠짐없이 구독한다", () => {
    const missing = [...new Set(journey.map((item) => item.type))].filter((type) => !EVENT_TYPES.includes(type));

    expect(missing).toEqual([]);
  });

  it("여정의 어떤 이벤트도 요약 없이 떨어지지 않는다", () => {
    panel(journey);

    expect(screen.queryAllByText("상세 기록됨")).toHaveLength(0);
  });

  it("선별 결과를 서버가 싣는 확정·미결·제외로 읽는다", () => {
    panel(journey);

    expect(screen.queryByText(/^선별 0/)).not.toBeInTheDocument();
    expect(screen.getAllByText("확정 2 · 미결 1 · 제외 1").length).toBeGreaterThan(0);
    expect(screen.getAllByText("확정 4 · 미결 0 · 제외 0").length).toBeGreaterThan(0);
  });

  it("은행B 를 앞 step 응답값에서 발견했다는 사실을 남긴다", () => {
    panel(journey);

    expect(screen.getAllByText("은행B — relief_claim.fraud_account.bank 응답값으로 실행 중 확정").length).toBeGreaterThan(0);
    expect(screen.getAllByText("은행A가 확인한 수취은행 — relief_claim 응답 뒤 확정").length).toBeGreaterThan(0);
  });

  it("추가 정보 요구와 추가 동의, 같은 task 재개를 타임라인에 그린다", () => {
    // 재개가 새 요청이 아니라 같은 A2A Task 를 잇는다는 사실은 이 id 가 같은지로만 읽힌다
    const taskId = taskIdOf("input_requested");
    expect(taskIdOf("task_resumed")).toBe(taskId);

    panel(journey);

    expect(screen.getByText(`명의보호 — address 추가 요구 · A2A task ${taskId}`)).toBeVisible();
    expect(screen.getByText("명의보호 — address 추가 제공 승인")).toBeVisible();
    expect(screen.getByText(`명의보호 — address 전달, 같은 A2A task ${taskId} 재개`)).toBeVisible();
    expect(screen.getByText("명의보호 · TASK_STATE_INPUT_REQUIRED")).toBeVisible();
  });

  it("추가 확인을 요구받은 기관은 진행 중으로 남지 않는다", () => {
    panel(upToFirst("input_requested"));

    expect(within(row("명의보호")).getByText("추가 확인 대기")).toBeVisible();
    expect(within(row("명의보호")).queryByText("진행 중")).not.toBeInTheDocument();
    expect(within(row("은행A")).getByText("진행 중")).toBeVisible();
  });

  // 정책 밖 요구는 delegation_failed 없이 Work 를 닫는다 (dispatch.py) — 여정 픽스처에 없는 형제 분기다
  it("정책 밖 요구로 거절된 위임도 진행 중으로 남지 않는다", () => {
    panel([
      event(4, "delegation_started", { step_id: "identity_block", agent_id: "credit-guard", wave: 0 }, "work-4"),
      event(5, "input_rejected", {
        step_id: "identity_block", agent_id: "credit-guard", requested: ["resident_registration_number"],
        allowed: ["address"], reason: "정책의 optional 에 없는 필드를 요구했다",
      }, "work-4"),
    ]);

    expect(within(row("명의보호")).getByText("실패")).toBeVisible();
    expect(within(row("명의보호")).queryByText("진행 중")).not.toBeInTheDocument();
    expect(within(progress()).getByText("정책의 optional 에 없는 필드를 요구했다")).toBeVisible();
  });

  it("재개된 위임은 완료로 돌아오고 없는 경과 시간을 지어내지 않는다", () => {
    panel(journey);

    expect(within(row("명의보호")).getByText("완료")).toBeVisible();
    expect(within(row("명의보호")).queryByText(/초$/)).not.toBeInTheDocument();
  });

  it("기관 위임의 시작과 서버가 확정한 완료 결과를 표시한다", () => {
    panel(journey);

    expect(within(row("은행A")).getByText("웨이브 0")).toBeVisible();
    // 접수번호는 채번일이 들어가 픽스처를 다시 캡처하면 바뀐다 — 값을 여기 적지 않는다
    for (const prefix of ["BANKA", "BANKB"]) {
      const issued = journey
        .map((event) => readString(event.detail, "receipt_number"))
        .find((value) => value?.startsWith(prefix))!;
      expect(within(progress()).getByText(issued)).toBeVisible();
    }
  });

  it("접수번호를 이어받은 기관 앞에 바통 장면을 그린다", () => {
    panel(journey);

    expect(within(progress()).getByText("은행A → 은행B 접수번호 중계")).toBeVisible();
  });

  it("출발지를 모르는 중계 이벤트로는 바통 장면을 만들지 않는다", () => {
    panel([
      event(7, "relay_started", { to_step: "suspend", carried: ["requester_receipt_number"] }),
      event(8, "delegation_started", { step_id: "suspend", agent_id: "bank-b", wave: 1 }, "work-8"),
    ]);

    expect(screen.queryByText(/접수번호 중계$/)).not.toBeInTheDocument();
  });

  it("위임 실패 코드와 메시지를 숨기지 않는다", () => {
    panel([event(4, "delegation_failed", {
      step_id: "suspend", agent_id: "bank-b", code: "relay_source_failed", message: "은행A 접수번호가 없습니다",
    })]);

    expect(screen.getByText("relay_source_failed")).toBeVisible();
    expect(screen.getByText("은행A 접수번호가 없습니다")).toBeVisible();
  });

  it("알 수 없는 타입도 타임라인에 남긴다", () => {
    panel([event(3, "new_audit_evidence", { note: "새 증거" })]);

    expect(screen.getAllByText("new_audit_evidence")).toHaveLength(1);
  });
});
