import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import inboxCompletedFixture from "@/fixtures/inbox-completed.json";
import inboxInputRequiredFixture from "@/fixtures/inbox-input-required.json";
import inboxMandateFixture from "@/fixtures/inbox-mandate.json";
import type { DeadlineInboxItem, InboxItem, InputRequiredInboxItem, PoliceReportInboxItem } from "@/types/api";

import Inbox from "./Inbox";

vi.mock("@/lib/api");

// step 0 이 서버에서 캡처한 실제 인박스 응답이다 — 항목 타입마다 키가 다르다
const inputRequiredItems = inboxInputRequiredFixture.items as unknown as InboxItem[];
const inputRequired = inputRequiredItems.find(
  (item): item is InputRequiredInboxItem => item.type === "input_required",
)!;
const police = (inboxMandateFixture.items as unknown as InboxItem[]).find(
  (item): item is PoliceReportInboxItem => item.type === "police_report",
)!;
const deadline = (inboxCompletedFixture.items as unknown as InboxItem[]).find(
  (item): item is DeadlineInboxItem => item.type === "deadline",
)!;

describe("Inbox", () => {
  afterEach(() => vi.useRealTimers());

  it("항목이 없으면 필요한 판단이 없음을 표시한다", () => {
    render(<Inbox items={[]} onOpenPoliceReport={vi.fn()} onOpenInputRequest={vi.fn()} />);

    expect(screen.getByText("지금 필요한 판단이 없다")).toBeVisible();
  });

  it("경찰 신고 항목을 누르면 해당 Work의 입력 폼을 연다", () => {
    const onOpenPoliceReport = vi.fn();
    render(<Inbox
      items={[police]}
      onOpenPoliceReport={onOpenPoliceReport}
      onOpenInputRequest={vi.fn()}
    />);

    fireEvent.click(screen.getByRole("button", { name: police.title }));
    expect(onOpenPoliceReport).toHaveBeenCalledWith(police.work_id);
  });

  it("시한 항목에 due_at과 남은 일수를 표시한다", () => {
    const [year, month, day] = deadline.due_at!.split("-").map(Number);
    vi.useFakeTimers();
    vi.setSystemTime(new Date(year, month - 1, day - 3, 12));
    render(<Inbox items={[deadline]} onOpenPoliceReport={vi.fn()} onOpenInputRequest={vi.fn()} />);

    expect(screen.getByText(new RegExp(`${deadline.due_at} · D-3`))).toBeVisible();
  });

  it("서버가 준 추가 확인 항목을 띄우고 누르면 해당 Work의 카드를 연다", () => {
    const onOpenInputRequest = vi.fn();
    render(<Inbox
      items={inputRequiredItems}
      onOpenPoliceReport={vi.fn()}
      onOpenInputRequest={onOpenInputRequest}
    />);

    const button = screen.getByRole("button", { name: /명의도용 차단 등록/ });
    fireEvent.click(button);
    expect(onOpenInputRequest).toHaveBeenCalledWith(inputRequired.work_id);
  });
});
