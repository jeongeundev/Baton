import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import cardFixture from "@/fixtures/consent-card.json";
import dispatchStartedFixture from "@/fixtures/dispatch-started.json";
import issuedFixture from "@/fixtures/issued-mandate.json";
import { ApiError, issueMandate, revokeMandate, startDispatch } from "@/lib/api";
import type { ConsentCard as ConsentCardData, DispatchStarted, IssuedMandate } from "@/types/api";

import MandateCard from "./MandateCard";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, issueMandate: vi.fn(), revokeMandate: vi.fn(), startDispatch: vi.fn() };
});

// step 0 이 서버에서 캡처한 실제 응답이다 — JSON import 는 union 을 넓은 string 으로 추론하므로 좁혀 쓴다
const issued = issuedFixture as unknown as IssuedMandate;
const steps = (cardFixture as unknown as ConsentCardData).scope.steps;
const dispatched = dispatchStartedFixture as unknown as DispatchStarted;

const openedSources: string[] = [];
class CountingEventSource {
  constructor(url: string | URL) { openedSources.push(String(url)); }
  addEventListener() {}
  close() {}
}

describe("위임장 카드", () => {
  beforeEach(() => {
    openedSources.length = 0;
    vi.stubGlobal("EventSource", CountingEventSource);
    vi.mocked(issueMandate).mockReset().mockResolvedValue(issued);
    vi.mocked(startDispatch).mockReset().mockResolvedValue(dispatched);
    vi.mocked(revokeMandate).mockReset().mockResolvedValue({
      id: issued.mandate_id, session_id: "session-1", scope: { grants: issued.grants },
      issued_at: issued.issued_at, expires_at: issued.expires_at, signature: "signature",
      revoked_at: "2026-09-02T05:40:00+09:00",
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it("승인 한 번으로 위임장을 발급한 뒤 위임을 출발시킨다", async () => {
    const calls: string[] = [];
    vi.mocked(issueMandate).mockImplementation(async () => { calls.push("issue"); return issued; });
    vi.mocked(startDispatch).mockImplementation(async () => { calls.push("dispatch"); return dispatched; });
    render(<MandateCard sessionId="session-1" steps={steps} hasMandate={false} dispatched={false} />);

    expect(screen.getByText("은행A (주거래·송금 은행)에게 피해구제 신청 접수 수행을 허용")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));

    await waitFor(() => expect(startDispatch).toHaveBeenCalledWith("session-1"));
    expect(calls).toEqual(["issue", "dispatch"]);
    expect(screen.getByText(/실행 중/)).toBeVisible();
    expect(screen.getByText(issued.expires_at)).toBeVisible();
  });

  it("발급된 위임장의 step 단위 범위를 사람이 읽는 문장으로 보여준다", async () => {
    const { container } = render(<MandateCard sessionId="session-1" steps={steps} hasMandate={false} dispatched={false} />);
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));

    expect(await screen.findByText("은행A가 확인한 수취은행에게 사기계좌 지급정지 요청 수행을 허용")).toBeVisible();
    expect(screen.getByText("명의보호 통합 창구 (데모용 가상 기관)에게 명의도용 차단 등록 수행을 허용")).toBeVisible();
    expect(container.textContent).not.toContain("undefined");
  });

  it("이미 실행 중 응답은 오류 대신 실행 중 상태로 유지한다", async () => {
    vi.mocked(startDispatch).mockRejectedValue(
      new ApiError(409, "execution_already_started", "이미 실행 중이거나 끝난 세션이다"),
    );
    render(<MandateCard sessionId="session-1" steps={steps} hasMandate={false} dispatched={false} />);
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));

    expect(await screen.findByText("이미 실행 중")).toBeVisible();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("발급된 위임장을 철회할 수 있다", async () => {
    render(<MandateCard sessionId="session-1" steps={steps} hasMandate={false} dispatched={false} />);
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));
    fireEvent.click(await screen.findByRole("button", { name: "위임장 철회" }));

    await waitFor(() => expect(revokeMandate).toHaveBeenCalledWith("session-1"));
  });

  it("서버가 준 활성 위임장 상태에서는 재승인 없이 철회만 보여준다", () => {
    render(<MandateCard
      sessionId="session-1"
      steps={steps}
      hasMandate
      dispatched
      expiresAt={issued.expires_at}
    />);

    expect(screen.queryByRole("button", { name: "위임장 승인하고 신청 제출" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "위임장 철회" })).toBeVisible();
    expect(screen.getByText(issued.expires_at)).toBeVisible();
  });

  it("철회 후 서버가 다시 위임장 없음을 알리면 승인 버튼이 돌아온다", async () => {
    const onRevoked = vi.fn();
    const { rerender } = render(<MandateCard
      sessionId="session-1" steps={steps} hasMandate dispatched={false}
      expiresAt={issued.expires_at} onRevoked={onRevoked}
    />);

    fireEvent.click(screen.getByRole("button", { name: "위임장 철회" }));
    await waitFor(() => expect(onRevoked).toHaveBeenCalledOnce());

    rerender(<MandateCard
      sessionId="session-1" steps={steps} hasMandate={false} dispatched={false}
      expiresAt={null} onRevoked={onRevoked}
    />);

    expect(screen.getByText("위임장이 철회되었습니다.")).toBeVisible();
    expect(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" })).toBeVisible();
  });

  it("자체 이벤트 스트림을 열지 않는다", () => {
    render(<MandateCard sessionId="session-1" steps={steps} hasMandate dispatched={false} />);

    expect(openedSources).toEqual([]);
  });
});
