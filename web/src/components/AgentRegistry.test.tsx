import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import journeyFixture from "@/fixtures/events.json";
import registrationRejectedFixture from "@/fixtures/registration-rejected.json";
import networkAfterFixture from "@/fixtures/network-after-registration.json";
import registryFixture from "@/fixtures/registry.json";
import { getNetwork, registerAgent } from "@/lib/api";
import type { AuditEvent, Network, RegisteredAgent } from "@/types/api";

import AgentRegistry from "./AgentRegistry";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getNetwork: vi.fn(), registerAgent: vi.fn() };
});

// step 0 이 서버에서 캡처한 레지스트리·등록 거부 응답과 감사 이벤트다
const journey = journeyFixture as unknown as AuditEvent[];
const agents = registryFixture.items as unknown as RegisteredAgent[];
const seeded = agents.find((agent) => agent.scope === "global")!;
const registered = agents.find((agent) => agent.scope === "session")!;
const rejection = registrationRejectedFixture as { accepted: false; reason_code: string; reason: string };
const rejectedEvent = journey.find((event) => event.type === "agent_registration_rejected")!;
// 명의보호가 등록된 뒤의 네트워크 — 등록이 어떤 업무를 성립시키는지가 여기 있다
const networkAfter = networkAfterFixture as unknown as Network;
const joined = networkAfter.agents.find((agent) => agent.id === "credit-guard")!;

function renderRegistry(events: AuditEvent[] = [], onRegistered = vi.fn()) {
  render(
    <AgentRegistry
      sessionId="session-1"
      agents={agents}
      events={events}
      onRegistered={onRegistered}
    />,
  );
  return onRegistered;
}

describe("AgentRegistry", () => {
  beforeEach(() => vi.clearAllMocks());

  it("등록 폼을 목록보다 먼저 보여준다", () => {
    renderRegistry();

    // 등록하러 온 기관이 스크롤 없이 바로 폼을 만나야 한다
    expect(screen.getAllByRole("heading").map((heading) => heading.textContent)).toEqual([
      "Agent Card 등록",
      "등록된 Agent",
      "최근 등록 시도",
    ]);
  });

  // 기능명세서가 심사자에게 안내한 URL 이 card-c 다. 그것이 첫 후보여야 서류대로 따라온
  // 심사자가 대표 흐름인 상담에서 등록의 효과를 본다 — credit-guard 를 먼저 눌러 등록하면
  // 상담 결과는 그대로라 등록이 아무 일도 하지 않은 것처럼 보인다.
  it("등록되지 않은 인증 기관을 모두 내놓되 card-c 가 먼저다", () => {
    render(
      <AgentRegistry
        sessionId="session-1"
        agents={agents.filter((agent) => agent.id !== "credit-guard")}
        events={[]}
        onRegistered={vi.fn()}
      />,
    );

    expect(
      screen.getAllByRole("button", { name: /agents\// }).map((button) => button.textContent),
    ).toEqual([
      "http://localhost:8000/agents/card-c",
      "http://localhost:8000/agents/credit-guard",
    ]);
  });

  it("card-c 후보를 누르면 그 URL 이 채워진다", () => {
    renderRegistry();

    fireEvent.click(screen.getByRole("button", { name: /agents\/card-c/ }));

    expect(screen.getByLabelText(/Agent Card URL/)).toHaveValue(
      "http://localhost:8000/agents/card-c",
    );
  });

  // 심사자는 어떤 URL 을 넣어야 하는지 모른다 — 아직 등록되지 않은 인증 기관을 눌러 채우게 한다
  it("아직 등록되지 않은 인증 기관을 눌러 URL 을 채운다", () => {
    render(
      <AgentRegistry
        sessionId="session-1"
        agents={agents.filter((agent) => agent.id !== "credit-guard")}
        events={[]}
        onRegistered={vi.fn()}
      />,
    );

    const candidate = screen.getByRole("button", { name: /agents\/credit-guard/ });
    fireEvent.click(candidate);

    expect(screen.getByLabelText(/Agent Card URL/)).toHaveValue(
      "http://localhost:8000/agents/credit-guard",
    );
  });

  it("이미 등록된 기관은 후보로 내놓지 않는다", () => {
    renderRegistry();

    expect(screen.queryByRole("button", { name: /agents\/credit-guard/ })).toBeNull();
  });

  it("등록에 성공하면 그 기관이 참여하게 된 업무를 알려준다", async () => {
    vi.mocked(registerAgent).mockResolvedValue({ accepted: true, agent: { ...registered, id: joined.id, name: joined.name } });
    vi.mocked(getNetwork).mockResolvedValue(networkAfter);
    renderRegistry();

    fireEvent.change(screen.getByLabelText(/Agent Card URL/), {
      target: { value: "https://baton.test/agents/credit-guard" },
    });
    fireEvent.submit(screen.getByRole("button", { name: "Agent 등록" }));

    const status = await screen.findByRole("status");
    expect(within(status).getByText("보이스피싱 긴급 대응")).toBeVisible();
    expect(within(status).getByText("명의도용 차단 등록")).toBeVisible();
    expect(within(status).getByText("이 업무가 실행 가능해졌습니다")).toBeVisible();
  });

  it("등록된 Agent 정보와 범위 배지를 표시한다", () => {
    renderRegistry();

    expect(screen.getByText(seeded.name)).toBeVisible();
    expect(screen.getByText(seeded.skills[0].name)).toBeVisible();
    expect(screen.getByText(registered.name)).toBeVisible();
    expect(screen.getByText(registered.skills[0].name)).toBeVisible();
    expect(screen.getAllByText("기본 등록")).toHaveLength(
      agents.filter((agent) => agent.scope === "global").length,
    );
    expect(screen.getByText("이 세션에서 등록")).toBeVisible();
  });

  it("등록 성공 시 서버 목록을 다시 조회한다", async () => {
    vi.mocked(registerAgent).mockResolvedValue({ accepted: true, agent: registered });
    const onRegistered = renderRegistry();

    fireEvent.change(screen.getByLabelText("Agent Card URL"), {
      target: { value: registered.card_url },
    });
    fireEvent.click(screen.getByRole("button", { name: "Agent 등록" }));

    await waitFor(() => expect(onRegistered).toHaveBeenCalledOnce());
    expect(screen.getByText(`${registered.name} 등록 완료`)).toBeVisible();
    expect(screen.getByLabelText("Agent Card URL")).toHaveValue("");
  });

  it("등록 거부 시 서버 사유를 그대로 표시하고 목록을 다시 조회하지 않는다", async () => {
    vi.mocked(registerAgent).mockResolvedValue(rejection);
    const onRegistered = renderRegistry();

    fireEvent.change(screen.getByLabelText("Agent Card URL"), {
      target: { value: "https://untrusted.example/agent" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Agent 등록" }));

    expect(await screen.findByText(rejection.reason_code)).toBeVisible();
    expect(screen.getByText(rejection.reason)).toBeVisible();
    expect(onRegistered).not.toHaveBeenCalled();
  });

  it("최근 등록 거부 이벤트의 사유를 표시한다", () => {
    renderRegistry([rejectedEvent]);

    expect(screen.getByText("Agent 등록 거부")).toBeVisible();
    expect(screen.getAllByText(String(rejectedEvent.detail.reason_code)).length).toBeGreaterThan(0);
    expect(screen.getAllByText(String(rejectedEvent.detail.reason)).length).toBeGreaterThan(0);
  });

  it("형식이 잘못된 URL 도 프론트에서 막지 않고 서버 검증에 맡긴다", async () => {
    // 여정에 없는 거부 사유다 — 실제 거부 응답의 키 구조에서 파생시킨다
    vi.mocked(registerAgent).mockResolvedValue({
      ...rejection,
      reason_code: "invalid_card_url",
      reason: "Agent Card URL 이 아니다",
    });
    renderRegistry();

    const input = screen.getByLabelText("Agent Card URL");
    expect(input).not.toHaveAttribute("required");
    expect(input).not.toHaveAttribute("type", "url");

    fireEvent.change(input, { target: { value: "not-a-url" } });
    fireEvent.click(screen.getByRole("button", { name: "Agent 등록" }));

    await waitFor(() => expect(registerAgent).toHaveBeenCalledWith("session-1", "not-a-url"));
  });

  it("등록 시도 이력은 최근 5건까지만 보여준다", () => {
    renderRegistry(Array.from({ length: 7 }, (_, index) => ({
      ...rejectedEvent,
      id: index + 1,
      occurred_at: `2026-09-02T0${index}:00:00+09:00`,
      detail: { ...rejectedEvent.detail, reason_code: `code-${index}`, reason: `사유 ${index}` },
    })));

    expect(screen.getByText("사유 6")).toBeVisible();
    expect(screen.getByText("사유 2")).toBeVisible();
    expect(screen.queryByText("사유 1")).toBeNull();
    expect(screen.queryByText("사유 0")).toBeNull();
  });
});
