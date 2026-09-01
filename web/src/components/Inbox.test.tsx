import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import inboxFixture from "@/fixtures/inbox-input-required.json";
import type { InboxItem } from "@/types/api";

import Inbox from "./Inbox";

vi.mock("@/lib/api");

describe("Inbox", () => {
  afterEach(() => vi.useRealTimers());

  it("항목이 없으면 필요한 판단이 없음을 표시한다", () => {
    render(<Inbox items={[]} onOpenPoliceReport={vi.fn()} onOpenInputRequest={vi.fn()} />);

    expect(screen.getByText("지금 필요한 판단이 없다")).toBeVisible();
  });

  it("경찰 신고 항목을 누르면 해당 Work의 입력 폼을 연다", () => {
    const onOpenPoliceReport = vi.fn();
    render(<Inbox
      items={[{ type: "police_report", work_id: "police-1", title: "경찰 사건접수번호 입력" }]}
      onOpenPoliceReport={onOpenPoliceReport}
      onOpenInputRequest={vi.fn()}
    />);

    fireEvent.click(screen.getByRole("button", { name: "경찰 사건접수번호 입력" }));
    expect(onOpenPoliceReport).toHaveBeenCalledWith("police-1");
  });

  it("시한 항목에 due_at과 남은 일수를 표시한다", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 7, 25, 12));
    render(<Inbox
      items={[{ type: "deadline", work_id: "deadline-1", title: "서면 서류 제출", due_at: "2026-08-28" }]}
      onOpenPoliceReport={vi.fn()}
      onOpenInputRequest={vi.fn()}
    />);

    expect(screen.getByText(/2026-08-28 · D-3/)).toBeVisible();
  });

  it("서버가 준 추가 확인 항목을 띄우고 누르면 해당 Work의 카드를 연다", () => {
    const onOpenInputRequest = vi.fn();
    render(<Inbox
      items={inboxFixture.items as unknown as InboxItem[]}
      onOpenPoliceReport={vi.fn()}
      onOpenInputRequest={onOpenInputRequest}
    />);

    const button = screen.getByRole("button", { name: /명의도용 차단 등록/ });
    fireEvent.click(button);
    expect(onOpenInputRequest).toHaveBeenCalledWith("7eb4d7bb52344af1931c8c782d6d13e5");
  });
});
