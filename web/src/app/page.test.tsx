import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import Page from "./page";

describe("루트 페이지", () => {
  it("렌더된다", () => {
    render(<Page />);

    expect(screen.getByText("Baton")).toBeInTheDocument();
  });
});
