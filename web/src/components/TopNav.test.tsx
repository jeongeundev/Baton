import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import { saveSessionId } from "@/lib/session-storage";

import TopNav from "./TopNav";

describe("TopNav", () => {
  beforeEach(() => localStorage.clear());

  it("네 화면으로 가는 길을 늘 보여준다", () => {
    render(<TopNav />);

    expect(screen.getByRole("link", { name: "Baton" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Agent 디렉토리" })).toHaveAttribute("href", "/directory");
    expect(screen.getByRole("link", { name: "기관 콘솔" })).toHaveAttribute("href", "/corp");
    expect(screen.getByRole("link", { name: "Workspace" })).toBeInTheDocument();
  });

  it("세션이 없으면 Workspace 링크가 Home 을 가리킨다", () => {
    render(<TopNav />);

    expect(screen.getByRole("link", { name: "Workspace" })).toHaveAttribute("href", "/");
  });

  it("세션이 있으면 그 Workspace 로 바로 간다", () => {
    saveSessionId("session-7");
    render(<TopNav />);

    expect(screen.getByRole("link", { name: "Workspace" })).toHaveAttribute(
      "href",
      "/session/session-7",
    );
  });
});
