import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import sessionFixture from "@/fixtures/session.json";
import type { SessionInfo } from "@/types/api";

import ProfileSummary from "./ProfileSummary";

// step 0 이 서버에서 캡처한 실제 세션 응답이다 — 마스킹은 서버가 하고 화면은 그 문자열을 그대로 쓴다
const { profile } = sessionFixture as unknown as SessionInfo;

it("서버가 마스킹한 프로필 문자열을 그대로 표시한다", () => {
  render(<ProfileSummary profile={profile} />);

  const { holder, accounts, period, transaction_count: transactionCount } = profile;
  expect(screen.getByText(`${holder.name} · ${holder.birth_date} · ${holder.address}`)).toBeVisible();
  expect(screen.getByText(`${holder.phone} · ${holder.mobile} · ${holder.email}`)).toBeVisible();
  for (const account of accounts) {
    expect(screen.getByText(`${account.account_num} · ${account.prod_name}`)).toBeVisible();
  }
  expect(screen.getByText(`${period.from_date}–${period.to_date}`)).toBeVisible();
  expect(screen.getByText(`${transactionCount}건`)).toBeVisible();
  expect(screen.getByText(/허브가 보관하는 것은 이 요약뿐/)).toBeVisible();
});

// 합성 데이터라는 사실은 그 데이터를 실제로 쓰는 이 화면에서 알린다 — Home 은 진입만 맡는다
it("보고 있는 프로필이 합성 데이터임을 함께 알린다", () => {
  render(<ProfileSummary profile={profile} />);

  expect(screen.getByText(/마이데이터 표준 규격의 합성 데이터/)).toBeVisible();
  expect(screen.getByText(/실제 계좌를 연결하지 않습니다/)).toBeVisible();
});
