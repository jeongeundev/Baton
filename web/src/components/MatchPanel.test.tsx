import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import matchFixture from "@/fixtures/consult-match.json";
import afterFixture from "@/fixtures/consult-match-after-registration.json";
import type { ConsultMatch } from "@/types/api";

import MatchPanel from "./MatchPanel";

const match = matchFixture as unknown as ConsultMatch;
const afterRegistration = afterFixture as unknown as ConsultMatch;

function renderPanel(overrides: Partial<React.ComponentProps<typeof MatchPanel>> = {}) {
  const props = {
    match,
    selected: match.recommended.map((item) => item.agent_id),
    onChange: vi.fn(),
    onConfirm: vi.fn(),
    onCancel: vi.fn(),
    busy: false,
    ...overrides,
  };
  render(<MatchPanel {...props} />);
  return props;
}

describe("MatchPanel", () => {
  it("목적을 어떻게 읽었고 어떤 능력이 필요한지 밝힌다", () => {
    renderPanel();

    expect(screen.getByText(match.goal)).toBeInTheDocument();
    expect(screen.getByText(new RegExp(match.capability!.name))).toBeInTheDocument();
    expect(screen.getByText(match.reason)).toBeInTheDocument();
  });

  // 선별이 실제로 일어났다는 것은 빠진 곳과 그 이유로만 확인된다
  it("선별되지 않은 AI 와 그 이유를 함께 보여준다", () => {
    renderPanel();

    expect(screen.getByText("선별되지 않은 AI")).toBeInTheDocument();
    for (const advisor of match.not_recommended) {
      expect(
        screen.getByText(new RegExp(`${advisor.name} — ${advisor.excluded_reason}`)),
      ).toBeInTheDocument();
    }
  });

  it("추천된 곳은 눌린 상태로 두고 각자 받는 정보를 밝힌다", () => {
    const props = renderPanel();
    const [first] = match.recommended;

    const button = screen.getByRole("button", { name: new RegExp(first.name) });
    expect(button).toHaveAttribute("aria-pressed", "true");
    expect(button).toHaveTextContent("받는 정보");

    fireEvent.click(button);
    expect(props.onChange).toHaveBeenCalledWith(
      match.recommended.slice(1).map((item) => item.agent_id),
    );
  });

  it("고른 수만큼 물어본다고 알리고 확인을 받는다", () => {
    const props = renderPanel();

    const confirm = screen.getByRole("button", { name: `${match.recommended.length}곳에 물어보기` });
    fireEvent.click(confirm);

    expect(props.onConfirm).toHaveBeenCalled();
  });

  it("한 곳도 고르지 않으면 물어볼 수 없다", () => {
    renderPanel({ selected: [] });

    expect(screen.getByRole("button", { name: "0곳에 물어보기" })).toBeDisabled();
  });

  // 등록이 곧 참여다 — 붙는 즉시 추천 대상이 늘어난다
  it("기관이 등록되면 추천 대상이 늘어난다", () => {
    expect(afterRegistration.recommended.length).toBeGreaterThan(match.recommended.length);
  });

  it("맡을 수 있는 능력이 없으면 등록으로 안내한다", () => {
    renderPanel({
      match: { ...match, matched: false, capability: null, recommended: [] },
    });

    expect(screen.getByText(/지금 네트워크로는 답할 수 없습니다/)).toBeInTheDocument();
    expect(screen.getByText(/기관 콘솔에서 그 회사의 AI 를 등록하면/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /물어보기/ })).toBeNull();
  });
});
