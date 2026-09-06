import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import registryFixture from "@/fixtures/registry.json";
import requestsFixture from "@/fixtures/requests.json";
import type { CompanyRequest, RegisteredAgent } from "@/types/api";

import CorpWorkflow from "./CorpWorkflow";

// step 0 이 서버에서 캡처한 레지스트리와 요청함이다 — 심사자가 등록한 명의보호만 scope 가 session 이다
const agents = registryFixture.items as unknown as RegisteredAgent[];
const globalAgent = agents.find((agent) => agent.scope === "global")!;
const sessionAgent = agents.find((agent) => agent.scope === "session")!;
const [request] = requestsFixture.items as unknown as CompanyRequest[];

describe("CorpWorkflow", () => {
  it("세션 등록 에이전트가 없으면 등록을 지금 할 일로 안내하고 등록 탭을 연다", () => {
    const onOpenTab = vi.fn();
    render(<CorpWorkflow agents={[globalAgent]} requests={[]} onOpenTab={onOpenTab} />);

    const registration = screen.getByRole("button", { name: /① Agent 등록/ });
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

    const registration = screen.getByRole("button", { name: /① Agent 등록/ });
    expect(registration).toHaveTextContent("완료");
    expect(registration).toHaveTextContent(sessionAgent.name);
    expect(registration).not.toHaveTextContent(globalAgent.name);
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
