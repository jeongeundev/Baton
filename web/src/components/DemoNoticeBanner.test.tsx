import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import DemoNoticeBanner from "./DemoNoticeBanner";

describe("DemoNoticeBanner", () => {
  it("서버와 동일한 데모 고지를 표시한다", () => {
    render(<DemoNoticeBanner />);

    expect(screen.getByText("데모 서비스 — 실제 피해 시 112·1332")).toBeInTheDocument();
  });
});
