import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import transferWorksFixture from "@/fixtures/transfer-works-completed.json";
import worksFixture from "@/fixtures/works-completed.json";
import { agentName } from "@/lib/event-labels";
import type { Work } from "@/types/api";

import CompletionSummary from "./CompletionSummary";

vi.mock("@/lib/api");

// step 0 이 서버에서 캡처한, 재개까지 끝난 Work 목록이다
const works = worksFixture.items as unknown as Work[];
const delegations = works.filter((item) => item.kind === "delegation");
const receipted = delegations.filter((item) => typeof item.detail.receipt_number === "string");
// 계좌이동 여정의 완료 Work — 사기와 무관한 업무에서도 같은 화면이 성립해야 한다
const transferWorks = transferWorksFixture.items as unknown as Work[];

describe("완료 요약", () => {
  it("Work에 실제 접수번호가 있는 기관만 집계하고 남은 시한을 강조한다", () => {
    // 실패 위임은 여정에 없다 — 접수번호가 남은 실패 Work 를 파생시켜 집계에서 빠지는지 본다
    const stale: Work = {
      ...receipted[0],
      id: "stale",
      agent_id: "bank-b",
      status: "failed",
      status_label: "실패",
      detail: { ...receipted[0].detail, receipt_number: "STALE-001" },
    };

    render(<CompletionSummary works={[...works, stale]} />);

    expect(screen.getByText(`처리한 기관 ${new Set(receipted.map((item) => item.agent_id)).size}곳`)).toBeVisible();
    expect(screen.getByText(`접수번호 ${receipted.length}개`)).toBeVisible();
    for (const item of receipted) {
      expect(screen.getByText(String(item.detail.receipt_number))).toBeVisible();
      expect(screen.getByText(agentName(item.agent_id!))).toBeVisible();
    }
    expect(screen.queryByText("STALE-001")).not.toBeInTheDocument();
    expect(screen.getByText(/신청서류\(신분증 사본 포함\) 제출/)).toBeVisible();
    expect(screen.getByText(/은행이 요청하면 사건사고사실확인원 추가/)).toBeVisible();
    expect(screen.queryByText(/초|분 경과/)).not.toBeInTheDocument();
  });

  it("미완료 시한 Work가 없으면 남은 시한을 만들지 않는다", () => {
    render(<CompletionSummary works={delegations} />);

    expect(screen.queryByText("남은 시한")).not.toBeInTheDocument();
  });

  it("기관이 응답에 담아 준 실제 변화를 서버가 준 라벨로 보여준다", () => {
    render(<CompletionSummary works={transferWorks} />);

    expect(screen.getByText("해지 후 이 계좌에 남은 자동이체")).toBeVisible();
    expect(screen.getByText("이 은행이 보유하게 된 자동이체")).toBeVisible();
  });

  it("사기 대응 전용 문구를 다른 업무에 붙이지 않는다", () => {
    render(<CompletionSummary works={transferWorks} />);

    expect(screen.queryByText(/환급/)).not.toBeInTheDocument();
    expect(screen.queryByText(/4개 기관/)).not.toBeInTheDocument();
    expect(screen.queryByText(/긴급 대응/)).not.toBeInTheDocument();
  });
});
