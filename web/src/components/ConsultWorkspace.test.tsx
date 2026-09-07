import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import advisorsFixture from "@/fixtures/consult-advisors.json";
import matchFixture from "@/fixtures/consult-match.json";
import openedFixture from "@/fixtures/consult-opened.json";
import threadFixture from "@/fixtures/consult-thread.json";
import turnFixture from "@/fixtures/consult-turn.json";
import {
  ApiError,
  askConsult,
  getConsultThread,
  listAdvisors,
  matchConsult,
  openConsultThread,
} from "@/lib/api";
import type { ConsultAdvisor, ConsultMatch, ConsultState, ConsultTurnResult } from "@/types/api";

import ConsultWorkspace from "./ConsultWorkspace";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    listAdvisors: vi.fn(),
    matchConsult: vi.fn(),
    getConsultThread: vi.fn(),
    openConsultThread: vi.fn(),
    askConsult: vi.fn(),
  };
});

const advisors = advisorsFixture as { items: ConsultAdvisor[] };
const match = matchFixture as unknown as ConsultMatch;
const opened = openedFixture as unknown as ConsultState;
const restored = threadFixture as unknown as ConsultState;
const asked = turnFixture as unknown as ConsultTurnResult;

const NOT_FOUND = new ApiError(404, "thread_not_found", "상담 스레드가 없다");
const GOAL = "해외여행에 좋은 카드";

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn();
  vi.mocked(listAdvisors).mockReset().mockResolvedValue(advisors);
  vi.mocked(matchConsult).mockReset().mockResolvedValue(match);
  vi.mocked(getConsultThread).mockReset().mockRejectedValue(NOT_FOUND);
  vi.mocked(openConsultThread).mockReset().mockResolvedValue(opened);
  vi.mocked(askConsult).mockReset().mockResolvedValue(asked);
});

function typeGoal(value = GOAL): void {
  fireEvent.change(screen.getByLabelText("금융 목적"), { target: { value } });
}

describe("ConsultWorkspace", () => {
  // 진입은 목록이 아니라 목적이다 — 금융사를 먼저 고르게 하지 않는다
  it("처음 열면 AI 목록이 아니라 목적을 묻는다", async () => {
    render(<ConsultWorkspace sessionId="s-1" />);

    expect(await screen.findByText("무엇을 찾고 계신가요?")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Workspace 의 금융사 AI" })).toBeNull();
    expect(listAdvisors).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "AI 찾기" })).toBeInTheDocument();
  });

  it("예시를 누르면 입력창만 채운다", async () => {
    render(<ConsultWorkspace sessionId="s-1" />);
    await screen.findByText("무엇을 찾고 계신가요?");

    fireEvent.click(screen.getByRole("button", { name: /해외여행에 좋은 신용카드/ }));

    expect((screen.getByLabelText("금융 목적") as HTMLTextAreaElement).value).toContain(
      "해외여행",
    );
    expect(matchConsult).not.toHaveBeenCalled();
  });

  it("목적을 보내면 능력에 맞는 기관을 추천하고 빠진 곳의 이유도 보여준다", async () => {
    render(<ConsultWorkspace sessionId="s-1" />);
    await screen.findByText("무엇을 찾고 계신가요?");

    typeGoal();
    fireEvent.click(screen.getByRole("button", { name: "AI 찾기" }));

    await waitFor(() => expect(matchConsult).toHaveBeenCalledWith("s-1", GOAL));
    expect(await screen.findByText(match.capability!.name, { exact: false })).toBeInTheDocument();
    for (const advisor of match.recommended) {
      expect(screen.getByRole("button", { name: new RegExp(advisor.name) })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    }
    for (const advisor of match.not_recommended) {
      // 같은 영역을 여러 회사가 맡아 이유 문구는 겹친다 — 어느 AI 가 빠졌는지까지 확인한다
      expect(
        screen.getByText(new RegExp(`${advisor.name} — ${advisor.excluded_reason}`)),
      ).toBeInTheDocument();
    }
    // 확인 전에는 어디에도 나가지 않는다
    expect(openConsultThread).not.toHaveBeenCalled();
    expect(askConsult).not.toHaveBeenCalled();
  });

  it("확인한 조합으로만 스레드를 열고 질의한다", async () => {
    render(<ConsultWorkspace sessionId="s-1" />);
    await screen.findByText("무엇을 찾고 계신가요?");
    typeGoal();
    fireEvent.click(screen.getByRole("button", { name: "AI 찾기" }));

    const [first, second] = match.recommended;
    fireEvent.click(await screen.findByRole("button", { name: new RegExp(second.name) }));
    fireEvent.click(screen.getByRole("button", { name: "1곳에 물어보기" }));

    await waitFor(() => expect(askConsult).toHaveBeenCalled());
    expect(openConsultThread).toHaveBeenCalledWith("s-1", match.capability!.id, [first.agent_id]);
    expect(askConsult).toHaveBeenCalledWith("s-1", opened.thread.id, GOAL, [first.agent_id]);
    expect(await screen.findByText(asked.turn.plan.goal)).toBeInTheDocument();
  });

  it("스레드가 열린 뒤에는 후속 질문이 바로 나간다", async () => {
    vi.mocked(getConsultThread).mockResolvedValue(restored);
    render(<ConsultWorkspace sessionId="s-1" />);
    await screen.findByText(restored.turns[0].message);

    typeGoal("B카드는 빼줘");
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));

    await waitFor(() => expect(askConsult).toHaveBeenCalled());
    expect(matchConsult).not.toHaveBeenCalled();
    expect(askConsult).toHaveBeenCalledWith(
      "s-1",
      restored.thread.id,
      "B카드는 빼줘",
      restored.thread.agent_ids,
    );
  });

  it("이미 진행 중인 스레드가 있으면 지난 대화와 그 영역의 AI 를 복구한다", async () => {
    vi.mocked(getConsultThread).mockResolvedValue(restored);
    render(<ConsultWorkspace sessionId="s-1" />);

    for (const turn of restored.turns) {
      expect(await screen.findByText(turn.message)).toBeInTheDocument();
    }
    expect(listAdvisors).toHaveBeenCalledWith("s-1", restored.thread.capability_id);
    expect(openConsultThread).not.toHaveBeenCalled();
  });

  // 실행할 수 없는 일을 할 수 있는 것처럼 보이게 하지 않는다
  it("맡을 수 있는 AI 가 없으면 등록으로 안내한다", async () => {
    vi.mocked(matchConsult).mockResolvedValue({
      ...match,
      matched: false,
      capability: null,
      recommended: [],
      reason: "이 목적을 담당하는 능력이 네트워크에 없다",
    });
    render(<ConsultWorkspace sessionId="s-1" />);
    await screen.findByText("무엇을 찾고 계신가요?");

    typeGoal("달나라 여행 상품 알려줘");
    fireEvent.click(screen.getByRole("button", { name: "AI 찾기" }));

    expect(await screen.findByText(/지금 네트워크로는 답할 수 없습니다/)).toBeInTheDocument();
    expect(screen.getByText(/이 목적을 담당하는 능력이 네트워크에 없다/)).toBeInTheDocument();
    expect(openConsultThread).not.toHaveBeenCalled();
  });

  it("실패하면 사유를 그대로 보여준다", async () => {
    vi.mocked(matchConsult).mockRejectedValue(
      new ApiError(422, "agent_not_available", "등록 기관이 아니다"),
    );
    render(<ConsultWorkspace sessionId="s-1" />);
    await screen.findByText("무엇을 찾고 계신가요?");

    typeGoal();
    fireEvent.click(screen.getByRole("button", { name: "AI 찾기" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("등록 기관이 아니다");
  });
});
