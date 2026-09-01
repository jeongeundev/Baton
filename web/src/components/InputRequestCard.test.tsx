import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import inboxFixture from "@/fixtures/inbox-input-required.json";
import { ApiError, resumeWork } from "@/lib/api";
import type { InboxItem, InputRequiredInboxItem } from "@/types/api";

import InputRequestCard from "./InputRequestCard";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/api")>(),
  resumeWork: vi.fn(),
}));

// step 0 이 서버에서 캡처한 실제 응답이다 — JSON import 는 union 을 넓은 string 으로 추론하므로 좁혀 쓴다
const item = (inboxFixture.items as unknown as InboxItem[])
  .find((entry): entry is InputRequiredInboxItem => entry.type === "input_required")!;

describe("추가 확인 요청 카드", () => {
  beforeEach(() => { vi.mocked(resumeWork).mockReset(); });

  it("기관·목적·요구 필드를 보여주고 입력 필드는 두지 않는다", () => {
    const { container } = render(
      <InputRequestCard sessionId="session-1" item={item} onResolved={vi.fn()} />,
    );

    expect(screen.getByText(item.agent_name)).toBeVisible();
    expect(screen.getByText(item.needs.purpose)).toBeVisible();
    expect(screen.getByText("address")).toBeVisible();
    expect(container.querySelector("input")).toBeNull();
    expect(container.querySelector("textarea")).toBeNull();
  });

  it("승인하면 같은 A2A task 재개를 요청한다", async () => {
    vi.mocked(resumeWork).mockResolvedValue({ started: true, work_id: item.work_id });
    const onResolved = vi.fn();
    render(<InputRequestCard sessionId="session-1" item={item} onResolved={onResolved} />);

    fireEvent.click(screen.getByRole("button", { name: "추가 제공에 동의" }));

    await waitFor(() => expect(resumeWork).toHaveBeenCalledWith("session-1", item.work_id, true));
    expect(onResolved).toHaveBeenCalledOnce();
  });

  it("거부하면 그 위임만 닫는다", async () => {
    vi.mocked(resumeWork).mockResolvedValue({
      started: false,
      work: {
        id: item.work_id, session_id: "session-1", kind: "delegation", title: item.title,
        status: "failed", agent_id: item.agent_id, due_at: null, detail: {},
        created_at: "2026-09-02T05:30:34+09:00", updated_at: "2026-09-02T05:31:00+09:00",
        workflow_id: "fraud_emergency", result_type: null, status_label: "실패",
      },
    });
    const onResolved = vi.fn();
    render(<InputRequestCard sessionId="session-1" item={item} onResolved={onResolved} />);

    fireEvent.click(screen.getByRole("button", { name: "추가 제공 거부" }));

    await waitFor(() => expect(resumeWork).toHaveBeenCalledWith("session-1", item.work_id, false));
    expect(onResolved).toHaveBeenCalledOnce();
  });

  it("서버가 거절하면 사유를 그대로 보여준다", async () => {
    vi.mocked(resumeWork).mockRejectedValue(
      new ApiError(409, "invalid_work_state", "추가 확인 대기 중인 Work가 아니다"),
    );
    render(<InputRequestCard sessionId="session-1" item={item} onResolved={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "추가 제공에 동의" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("추가 확인 대기 중인 Work가 아니다");
  });
});
