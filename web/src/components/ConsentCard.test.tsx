import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import beforeRegistrationFixture from "@/fixtures/consent-card-before-registration.json";
import cardFixture from "@/fixtures/consent-card.json";
import grantedFixture from "@/fixtures/granted-consent.json";
import { getConsentCard, grantConsent, revokeConsent } from "@/lib/api";
import type { ConsentCard as ConsentCardData, GrantedConsent } from "@/types/api";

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

// step 0 이 서버에서 캡처한 실제 응답이다 — JSON import 는 union 을 넓은 string 으로 추론하므로 좁혀 쓴다
const card = cardFixture as unknown as ConsentCardData;
const beforeRegistration = beforeRegistrationFixture as unknown as ConsentCardData;
const granted = grantedFixture as unknown as GrantedConsent;

describe("착수 동의 카드", () => {
  beforeEach(() => {
    vi.mocked(getConsentCard).mockReset().mockResolvedValue(card);
    vi.mocked(grantConsent).mockReset();
    vi.mocked(revokeConsent).mockReset();
  });

  it("동의 범위의 모든 step 을 업무·수행자·전달 필드 순서로 표시한다", async () => {
    const { container } = render(<ConsentCard sessionId="session-1" workflowId="fraud_emergency" approved={false} />);

    expect(await screen.findByText("피해구제 신청 접수")).toBeVisible();
    expect(screen.getByText("피해구제 신청 초안 작성")).toBeVisible();
    expect(screen.getByText("명의도용 차단 등록")).toBeVisible();
    expect(screen.getByText("사기계좌 지급정지 요청")).toBeVisible();
    expect(screen.getByText("은행A (주거래·송금 은행)")).toBeVisible();
    expect(screen.getByText("damage_transfer.amount_krw")).toBeVisible();
    expect(screen.getByText("resident_registration_number")).toBeVisible();
    expect(container.textContent).not.toContain("undefined");
  });

  it("제목은 workflow 가 선언한 업무 이름을 쓴다", async () => {
    // 두 번째 workflow 가 붙은 뒤로 "긴급 대응" 은 이 카드가 늘 말할 수 있는 문구가 아니다
    render(<ConsentCard sessionId="session-1" workflowId="fraud_emergency" approved={false} />);

    expect(
      await screen.findByRole("heading", { name: `승인 ① · ${card.title} 착수 동의` }),
    ).toBeVisible();
  });

  it("실행 중 기관이 확정되는 step 은 역할과 확정 시점을 함께 보여준다", async () => {
    render(<ConsentCard sessionId="session-1" workflowId="fraud_emergency" approved={false} />);

    expect(await screen.findByText("은행A가 확인한 수취은행")).toBeVisible();
    expect(screen.getByText("실행 중 인증 기관 자동 확정")).toBeVisible();
    expect(screen.getByText("requester_receipt_number")).toBeVisible();
  });

  it("법 조항이 붙은 위임 근거는 펼쳐보기 안에 둔다", async () => {
    render(<ConsentCard sessionId="session-1" workflowId="fraud_emergency" approved={false} />);

    const summaries = await screen.findAllByText("위임 근거");
    expect(summaries).toHaveLength(card.steps.length);
    // 접힌 채로 있어야 업무·수행자·필드가 먼저 읽힌다
    expect(screen.getByText(/피해구제 신청의 법정 접수처다/).closest("details")).not.toHaveAttribute("open");
    expect(screen.getByText(/file_relief_claim · resolved/)).toBeInTheDocument();
  });

  it("명의보호 미등록 상태에서는 제외된 step 의 사유를 표시한다", async () => {
    vi.mocked(getConsentCard).mockResolvedValue(beforeRegistration);
    render(<ConsentCard sessionId="session-1" workflowId="fraud_emergency" approved={false} />);

    expect(await screen.findByText(/등록·인증된 register_identity_theft_block 기관이 없다/)).toBeVisible();
    expect(screen.queryByText("명의도용 차단 등록")).not.toBeInTheDocument();
  });

  it("선택지를 선언하지 않은 workflow 는 라디오 없이 곧바로 동의할 수 있다", async () => {
    vi.mocked(getConsentCard).mockResolvedValue({ ...card, choice: null });
    vi.mocked(grantConsent).mockResolvedValue({ ...granted, choice: null });
    render(<ConsentCard sessionId="session-1" workflowId="fraud_emergency" approved={false} />);

    const button = await screen.findByRole("button", { name: "동의하고 대응 시작" });
    expect(button).toBeEnabled();
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    fireEvent.submit(button.closest("form")!);

    await waitFor(() => expect(grantConsent).toHaveBeenCalledWith("session-1", "fraud_emergency", null));
  });

  it("workflow 가 선언한 선택지를 골라야 동의할 수 있고 선택값을 서버에 보낸다", async () => {
    vi.mocked(grantConsent).mockResolvedValue(granted);
    render(<ConsentCard sessionId="session-1" workflowId="fraud_emergency" approved={false} />);

    const button = await screen.findByRole("button", { name: "동의하고 대응 시작" });
    expect(button).toBeDisabled();
    fireEvent.click(screen.getByRole("radio", { name: /검찰·수사기관 사칭/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "동의하고 대응 시작" })).toBeEnabled());
    fireEvent.submit(screen.getByRole("button", { name: "동의하고 대응 시작" }).closest("form")!);

    await waitFor(() => expect(grantConsent).toHaveBeenCalledWith("session-1", "fraud_emergency", "prosecutor_impersonation"));
  });

  it("승인된 동의를 철회할 수 있다", async () => {
    render(<ConsentCard sessionId="session-1" workflowId="fraud_emergency" approved onRevoked={vi.fn()} />);
    fireEvent.click(await screen.findByRole("button", { name: "동의 철회" }));
    await waitFor(() => expect(revokeConsent).toHaveBeenCalledWith("session-1"));
  });
});
