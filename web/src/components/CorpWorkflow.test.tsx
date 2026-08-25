import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { CompanyRequest, RegisteredAgent } from "@/types/api";

import CorpWorkflow from "./CorpWorkflow";

const globalAgent: RegisteredAgent = {
  id: "bank-a",
  name: "은행A",
  card_url: "https://bank-a.example/card",
  rpc_url: "https://bank-a.example/rpc",
  skills: [],
  institution: "bank-a",
  registered_at: "2026-08-25T00:00:00Z",
  registered_by: "system",
  owner_session_id: null,
  scope: "global",
};

const sessionAgent: RegisteredAgent = {
  ...globalAgent,
  id: "credit-guard",
  name: "명의보호",
  owner_session_id: "session-1",
  scope: "session",
};

const request: CompanyRequest = {
  work_id: "work-1",
  title: "지급정지 신청",
  status: "filed",
  status_label: "접수됨",
  result_type: null,
  created_at: "2026-08-25T00:00:00Z",
  updated_at: "2026-08-25T00:00:01Z",
  elapsed_ms: 1000,
  receipt_number: "BA-001",
  fields: [],
};

describe("CorpWorkflow", () => {
  it("세션 등록 에이전트가 없으면 등록을 지금 할 일로 안내하고 등록 탭을 연다", () => {
    const onOpenTab = vi.fn();
    render(<CorpWorkflow agents={[globalAgent]} requests={[]} onOpenTab={onOpenTab} />);

    const registration = screen.getByRole("button", { name: /① 에이전트 등록/ });
    expect(registration).toHaveTextContent("지금 할 일");
    fireEvent.click(registration);

    expect(onOpenTab).toHaveBeenCalledWith("registry");
  });

  it("세션에서 등록한 에이전트만 등록 완료 근거와 이름으로 표시한다", () => {
    render(<CorpWorkflow
      agents={[globalAgent, sessionAgent]}
      requests={[]}
      onOpenTab={vi.fn()}
    />);

    const registration = screen.getByRole("button", { name: /① 에이전트 등록/ });
    expect(registration).toHaveTextContent("완료");
    expect(registration).toHaveTextContent("명의보호");
  });

  it("미확인 요청이 있으면 접수 확인을 지금 할 일로 안내하고 남은 건수를 표시한다", () => {
    const onOpenTab = vi.fn();
    render(<CorpWorkflow agents={[sessionAgent]} requests={[request]} onOpenTab={onOpenTab} />);

    const acknowledgement = screen.getByRole("button", { name: /③ 접수 확인/ });
    expect(acknowledgement).toHaveTextContent("지금 할 일");
    expect(acknowledgement).toHaveTextContent("1건 남음");
    fireEvent.click(acknowledgement);
    expect(onOpenTab).toHaveBeenCalledWith("requests");
  });

  it("종착 결과가 있는 요청은 접수 확인의 남은 건수에서 제외한다", () => {
    render(<CorpWorkflow
      agents={[sessionAgent]}
      requests={[request, { ...request, work_id: "work-2", result_type: "draft_received" }]}
      onOpenTab={vi.fn()}
    />);

    expect(screen.getByRole("button", { name: /③ 접수 확인/ })).toHaveTextContent("1건 남음");
  });

  it("모든 요청이 확인되면 접수 확인과 사용자 상태 환류를 완료로 표시한다", () => {
    render(<CorpWorkflow
      agents={[sessionAgent]}
      requests={[{ ...request, status: "confirmed", status_label: "확인됨" }]}
      onOpenTab={vi.fn()}
    />);

    expect(screen.getByRole("button", { name: /③ 접수 확인/ })).toHaveTextContent("완료");
    expect(screen.getByText("④ 사용자 상태 환류").parentElement).toHaveTextContent("완료");
  });

  it("도착한 요청이 없으면 접수 확인에 남은 건수 대신 대기 문구를 표시한다", () => {
    render(<CorpWorkflow agents={[sessionAgent]} requests={[]} onOpenTab={vi.fn()} />);

    const acknowledgement = screen.getByRole("button", { name: /③ 접수 확인/ });
    expect(acknowledgement).toHaveTextContent("도착한 요청 없음");
    expect(acknowledgement).not.toHaveTextContent("0건 남음");
  });
});
