import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, issueMandate, revokeMandate, startDispatch } from "@/lib/api";

import MandateCard from "./MandateCard";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, issueMandate: vi.fn(), revokeMandate: vi.fn(), startDispatch: vi.fn() };
});

const issued = {
  mandate_id: "mandate-1",
  issued_at: "2026-08-25T14:00:00",
  expires_at: "2026-08-25T15:00:00",
  grants: { "bank-a": ["file_relief_claim"], "bank-b": ["suspend_fraud_account"] },
  revoked_at: null,
};

describe("위임장 카드", () => {
  beforeEach(() => {
    vi.mocked(issueMandate).mockReset().mockResolvedValue(issued);
    vi.mocked(startDispatch).mockReset().mockResolvedValue({ started: true, agents: ["bank-a", "bank-b"] });
    vi.mocked(revokeMandate).mockReset().mockResolvedValue({
      id: "mandate-1", session_id: "session-1", scope: { grants: issued.grants },
      issued_at: issued.issued_at, expires_at: issued.expires_at, signature: "signature",
      revoked_at: "2026-08-25T14:10:00",
    });
  });

  it("승인 한 번으로 위임장을 발급한 뒤 위임을 출발시킨다", async () => {
    const calls: string[] = [];
    vi.mocked(issueMandate).mockImplementation(async () => { calls.push("issue"); return issued; });
    vi.mocked(startDispatch).mockImplementation(async () => { calls.push("dispatch"); return { started: true, agents: ["bank-a"] }; });
    render(<MandateCard sessionId="session-1" grants={issued.grants} dispatched={false} />);

    expect(screen.getByText(/은행A에게 피해구제 신청 접수 수행을 허용/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));

    await waitFor(() => expect(startDispatch).toHaveBeenCalledWith("session-1"));
    expect(calls).toEqual(["issue", "dispatch"]);
    expect(screen.getByText(/실행 중/)).toBeVisible();
    expect(screen.getByText(issued.expires_at)).toBeVisible();
  });

  it("이미 실행 중 응답은 오류 대신 실행 중 상태로 유지한다", async () => {
    vi.mocked(startDispatch).mockRejectedValue(
      new ApiError(409, "execution_already_started", "이미 실행 중이거나 끝난 세션이다"),
    );
    render(<MandateCard sessionId="session-1" grants={issued.grants} dispatched={false} />);
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));

    expect(await screen.findByText("이미 실행 중")).toBeVisible();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("발급된 위임장을 철회할 수 있다", async () => {
    render(<MandateCard sessionId="session-1" grants={issued.grants} dispatched={false} />);
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));
    fireEvent.click(await screen.findByRole("button", { name: "위임장 철회" }));

    await waitFor(() => expect(revokeMandate).toHaveBeenCalledWith("session-1"));
  });

  it("새로고침으로 복구한 실행 상태에서도 재승인 없이 위임장을 철회할 수 있다", async () => {
    render(<MandateCard sessionId="session-1" grants={issued.grants} dispatched />);

    expect(screen.queryByRole("button", { name: "위임장 승인하고 신청 제출" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "위임장 철회" }));
    await waitFor(() => expect(revokeMandate).toHaveBeenCalledWith("session-1"));
  });
});
