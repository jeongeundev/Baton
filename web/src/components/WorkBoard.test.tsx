import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import awaitingInputFixture from "@/fixtures/works-awaiting-input.json";
import worksFixture from "@/fixtures/works-completed.json";
import { agentName } from "@/lib/event-labels";
import type { Work } from "@/types/api";

import WorkBoard from "./WorkBoard";

vi.mock("@/lib/api");

// step 0 이 서버에서 캡처한 실제 Work 목록이다 — 웨이브·접수번호·시한 근거를 서버가 detail 에 싣는다
const works = worksFixture.items as unknown as Work[];
const relayed = works.find((item) => item.detail.wave === 1)!;
const deadline = works.find((item) => item.kind === "deadline")!;

describe("WorkBoard", () => {
  afterEach(() => vi.useRealTimers());

  it("위임 Work의 기관·웨이브·접수번호와 서버 status_label을 그대로 표시한다", () => {
    render(<WorkBoard works={[relayed]} />);

    expect(screen.getByText(agentName(relayed.agent_id!))).toBeVisible();
    expect(screen.getByText(`웨이브 ${relayed.detail.wave}`)).toBeVisible();
    expect(screen.getByText(String(relayed.detail.receipt_number))).toBeVisible();
    expect(screen.getByText(relayed.status_label)).toBeVisible();
  });

  it("시한 Work에 서버 due_at의 남은 일수와 법적 근거·첨부·공휴일 미반영을 표시한다", () => {
    const [year, month, day] = deadline.due_at!.split("-").map(Number);
    vi.useFakeTimers();
    vi.setSystemTime(new Date(year, month - 1, day - 3, 12));
    render(<WorkBoard works={[deadline]} />);

    expect(screen.getByText(deadline.due_at!)).toBeVisible();
    expect(screen.getByText("D-3")).toBeVisible();
    expect(screen.getByText(String(deadline.detail.legal_basis))).toBeVisible();
    expect(screen.getByText(String(deadline.detail.required_attachment))).toBeVisible();
    expect(screen.getByText("공휴일은 반영하지 않은 근사치")).toBeVisible();
  });

  it("실패 Work의 서버 코드와 메시지를 표시한다", () => {
    // 여정은 전부 성공으로 끝난다 — 실패 Work 는 실제 위임 Work 에서 파생시킨다
    render(<WorkBoard works={[{
      ...relayed,
      status: "failed",
      status_label: "실패",
      detail: { code: "relay_source_failed", message: "은행A 접수번호가 없습니다" },
    }]} />);

    expect(screen.getByText("relay_source_failed")).toBeVisible();
    expect(screen.getByText("은행A 접수번호가 없습니다")).toBeVisible();
  });

  it("추가 확인 대기 Work를 서버 status_label 그대로 구분해 보여준다", () => {
    const awaiting = awaitingInputFixture.items as unknown as Work[];
    const waiting = awaiting.find((item) => item.status === "awaiting_input")!;
    render(<WorkBoard works={awaiting} />);

    const label = screen.getByText(waiting.status_label);
    expect(label).toBeVisible();
    expect(label.closest("article")).toHaveAttribute("id", `work-${waiting.id}`);
  });
});
