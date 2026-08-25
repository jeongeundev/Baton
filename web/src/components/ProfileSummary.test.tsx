import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import type { MaskedProfile } from "@/types/api";

import ProfileSummary from "./ProfileSummary";

it("서버가 마스킹한 프로필 문자열을 그대로 표시한다", () => {
  const profile: MaskedProfile = {
    institution_name: "은행A",
    holder: {
      name: "김*현",
      birth_date: "1991",
      address: "서울특별시 마포구",
      phone: "02-1234-****",
      mobile: "010-1234-****",
      email: "k**@example.com",
    },
    accounts: [{ account_num: "123******4567", prod_name: "입출금통장" }],
    transaction_count: 8,
    period: { from_date: "20260527", to_date: "20260825" },
    fetched_at: "2026-08-25T14:00:00",
  };

  render(<ProfileSummary profile={profile} />);

  expect(screen.getByText("김*현 · 1991 · 서울특별시 마포구")).toBeVisible();
  expect(screen.getByText("02-1234-**** · 010-1234-**** · k**@example.com")).toBeVisible();
  expect(screen.getByText("123******4567 · 입출금통장")).toBeVisible();
  expect(screen.getByText(/허브가 보관하는 것은 이 요약뿐/)).toBeVisible();
});
