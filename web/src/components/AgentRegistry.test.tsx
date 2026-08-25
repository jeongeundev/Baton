import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { registerAgent } from "@/lib/api";
import type { AuditEvent, RegisteredAgent } from "@/types/api";

import AgentRegistry from "./AgentRegistry";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, registerAgent: vi.fn() };
});

const agents: RegisteredAgent[] = [
  {
    id: "bank-a",
    name: "은행A 에이전트",
    card_url: "http://localhost:8000/agents/bank-a/.well-known/agent-card.json",
    rpc_url: "http://localhost:8000/agents/bank-a",
    skills: [{ id: "relief", name: "피해구제 접수", description: "", tags: [] }],
    institution: "은행A",
    registered_at: "2026-08-25T01:00:00Z",
    registered_by: "seed",
    owner_session_id: null,
    scope: "global",
  },
  {
    id: "credit-guard",
    name: "명의보호",
    card_url: "http://localhost:8000/agents/credit-guard/.well-known/agent-card.json",
    rpc_url: "http://localhost:8000/agents/credit-guard",
    skills: [{ id: "protect", name: "명의도용 차단", description: "", tags: [] }],
    institution: "금융감독원 + KAIT",
    registered_at: "2026-08-25T02:00:00Z",
    registered_by: "corp",
    owner_session_id: "session-1",
    scope: "session",
  },
];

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

  it("등록된 에이전트 정보와 범위 배지를 표시한다", () => {
    renderRegistry();

    expect(screen.getByText("은행A 에이전트")).toBeVisible();
    expect(screen.getByText("피해구제 접수")).toBeVisible();
    expect(screen.getByText("기본 등록")).toBeVisible();
    expect(screen.getByText("명의보호")).toBeVisible();
    expect(screen.getByText("이 세션에서 등록")).toBeVisible();
  });

  it("등록 성공 시 서버 목록을 다시 조회한다", async () => {
    vi.mocked(registerAgent).mockResolvedValue({ accepted: true, agent: agents[1] });
    const onRegistered = renderRegistry();

    fireEvent.change(screen.getByLabelText("Agent Card URL"), {
      target: { value: "http://localhost:8000/agents/credit-guard" },
    });
    fireEvent.click(screen.getByRole("button", { name: "에이전트 등록" }));

    await waitFor(() => expect(onRegistered).toHaveBeenCalledOnce());
    expect(screen.getByText("명의보호 등록 완료")).toBeVisible();
    expect(screen.getByLabelText("Agent Card URL")).toHaveValue("");
  });

  it("등록 거부 시 서버 사유를 그대로 표시하고 목록을 다시 조회하지 않는다", async () => {
    vi.mocked(registerAgent).mockResolvedValue({
      accepted: false,
      reason_code: "unlisted_host",
      reason: "인증 기관 목록에 없는 host 다: evil.example",
    });
    const onRegistered = renderRegistry();

    fireEvent.change(screen.getByLabelText("Agent Card URL"), {
      target: { value: "https://evil.example/agent" },
    });
    fireEvent.click(screen.getByRole("button", { name: "에이전트 등록" }));

    expect(await screen.findByText("unlisted_host")).toBeVisible();
    expect(screen.getByText("인증 기관 목록에 없는 host 다: evil.example")).toBeVisible();
    expect(onRegistered).not.toHaveBeenCalled();
  });

  it("최근 등록 거부 이벤트의 사유를 표시한다", () => {
    renderRegistry([{
      id: 7,
      session_id: "session-1",
      occurred_at: "2026-08-25T03:00:00Z",
      actor: "corp",
      type: "agent_registration_rejected",
      work_id: null,
      detail: {
        reason_code: "unlisted_path",
        reason: "인증 기관 목록에 없는 경로다: /unknown",
      },
    }]);

    expect(screen.getByText("unlisted_path")).toBeVisible();
    expect(screen.getByText("인증 기관 목록에 없는 경로다: /unknown")).toBeVisible();
  });
});
