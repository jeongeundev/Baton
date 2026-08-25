import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getConsentCard, grantConsent, revokeConsent } from "@/lib/api";
import type { ConsentCard as ConsentCardData } from "@/types/api";

import ConsentCard from "./ConsentCard";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    getConsentCard: vi.fn(),
    grantConsent: vi.fn(),
    revokeConsent: vi.fn(),
  };
});

const card: ConsentCardData = {
  situation: "fraud_emergency",
  selected: [{
    agent_id: "bank-a",
    name: "은행A",
    skill_id: "file_relief_claim",
    reason: "피해구제 신청의 법정 접수처다",
    depends_on: null,
  }, {
    agent_id: "bank-b",
    name: "은행B",
    skill_id: "suspend_fraud_account",
    reason: "송금은행의 요청을 받아 지급정지한다",
    depends_on: "bank-a",
  }],
  skipped: [{
    agent_id: "credit-guard",
    skill_id: "register_identity_theft_block",
    code: "not_registered",
    reason: "레지스트리에 등록되지 않았다",
  }],
  scope: {
    agents: ["bank-a", "bank-b"],
    grants: { "bank-a": ["file_relief_claim"], "bank-b": ["suspend_fraud_account"] },
    fields: { "bank-a": ["victim_name", "damage_transfer.amount_krw"], "bank-b": ["requester_receipt_number"] },
  },
  fraud_types: {
    prosecutor_impersonation: {
      label: "검찰·수사기관 사칭",
      statement: "검찰 또는 수사기관을 사칭한 연락에 속아 이체했다",
    },
  },
};

describe("착수 동의 카드", () => {
  beforeEach(() => {
    vi.mocked(getConsentCard).mockReset().mockResolvedValue(card);
    vi.mocked(grantConsent).mockReset();
    vi.mocked(revokeConsent).mockReset();
  });

  it("선별·제외 이유와 서버가 정한 전달 필드를 숨김없이 표시한다", async () => {
    render(<ConsentCard sessionId="session-1" approved={false} />);

    expect(await screen.findByText("피해구제 신청의 법정 접수처다")).toBeVisible();
    expect(screen.getByText("송금은행의 요청을 받아 지급정지한다")).toBeVisible();
    expect(screen.getByText("은행A 접수 후 이어 출발")).toBeVisible();
    expect(screen.getByText(/레지스트리에 등록되지 않았다/)).toBeVisible();
    expect(screen.getByText("victim_name")).toBeVisible();
    expect(screen.getByText("damage_transfer.amount_krw")).toBeVisible();
    expect(screen.getByText("requester_receipt_number")).toBeVisible();
  });

  it("사기 유형을 골라야 동의할 수 있고 선택값을 서버에 보낸다", async () => {
    vi.mocked(grantConsent).mockResolvedValue({
      id: "consent-1", session_id: "session-1", scope: card.scope,
      granted_at: "2026-08-25T14:00:00", revoked_at: null,
      fraud_type: "prosecutor_impersonation",
    });
    render(<ConsentCard sessionId="session-1" approved={false} />);

    const button = await screen.findByRole("button", { name: "동의하고 대응 시작" });
    expect(button).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /검찰·수사기관 사칭/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "동의하고 대응 시작" })).toBeEnabled());
    fireEvent.submit(screen.getByRole("button", { name: "동의하고 대응 시작" }).closest("form")!);

    await waitFor(() => expect(grantConsent).toHaveBeenCalledWith("session-1", "prosecutor_impersonation"));
  });

  it("승인된 동의를 철회할 수 있다", async () => {
    render(<ConsentCard sessionId="session-1" approved onRevoked={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "동의 철회" }));
    await waitFor(() => expect(revokeConsent).toHaveBeenCalledWith("session-1"));
  });
});
