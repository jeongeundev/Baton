import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import diagnosisFixture from "@/fixtures/diagnosis.json";
import networkFixture from "@/fixtures/network.json";
import sessionFixture from "@/fixtures/session.json";
import transferWorksFixture from "@/fixtures/transfer-works-completed.json";
import type { DiagnosisResponse, Network, SessionInfo, Work } from "@/types/api";
import type { Workspace } from "@/components/WorkspaceProvider";

import ConsentPage from "./consent/page";
import DiagnosisPage from "./diagnosis/page";
import ResultPage from "./result/page";
import RunPage from "./run/page";
import WorksPage from "./works/page";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn() }),
  usePathname: () => "/session/session-1/diagnosis",
}));

// 각 단계 화면은 Provider 가 계산해 둔 것만 읽는다 — 화면이 진행을 스스로 판정하지 않는다
const workspace = vi.hoisted(() => ({ current: null as unknown as Workspace }));
vi.mock("@/components/WorkspaceProvider", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/components/WorkspaceProvider")>();
  return { ...actual, useWorkspace: () => workspace.current };
});

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return { ...actual, getConsentCard: vi.fn().mockResolvedValue(null), askBrain: vi.fn() };
});

const session = sessionFixture as unknown as SessionInfo;
const network = networkFixture as unknown as Network;
const diagnosis = diagnosisFixture as unknown as DiagnosisResponse;
const works = (transferWorksFixture as unknown as { items: Work[] }).items;

function makeWorkspace(overrides: Partial<Workspace> = {}): Workspace {
  return {
    sessionId: "session-1",
    state: {
      sessionId: "session-1",
      session,
      network,
      diagnosis,
      selected: null,
      consentCard: null,
      inbox: [],
      works: [],
    },
    events: [],
    connected: true,
    agents: [],
    chooseAgents: vi.fn(),
    selectedWorkflowId: null,
    consentApproved: false,
    consentGranted: false,
    hasMandate: false,
    dispatched: false,
    finished: false,
    mandateExpiry: null,
    refresh: vi.fn(),
    preview: vi.fn(),
    setConsentCard: vi.fn(),
    markDispatched: vi.fn(),
    updateRemaining: vi.fn(),
    ...overrides,
  } as Workspace;
}

describe("① 금융정보·Agent 구성", () => {
  beforeEach(() => {
    push.mockReset();
    workspace.current = makeWorkspace();
  });

  // 어떤 Agent 가 필요한지 정하는 근거가 진단이다 — 순서가 뒤집히면 고를 이유를 모른다
  it("진단을 Agent 선택보다 먼저 보여준다", () => {
    render(<DiagnosisPage />);

    const diagnosisRegion = screen.getByRole("region", { name: "금융상황 진단" });
    const picker = screen.getByRole("region", { name: "Agent 선택" });
    expect(diagnosisRegion.compareDocumentPosition(picker)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  // 프로필 상세가 매 단계에 펼쳐져 있으면 정작 그 단계에서 할 일이 묻힌다
  it("프로필 상세는 접어 두고 눌러야 편다", () => {
    render(<DiagnosisPage />);

    expect(screen.queryByText(/서울특별시 강남구/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "자세히" }));
    expect(screen.getByText(/서울특별시 강남구/)).toBeVisible();
  });

  it("고른 Agent 가 없으면 다음 단계로 가는 길을 두지 않는다", () => {
    render(<DiagnosisPage />);

    expect(screen.queryByRole("link", { name: "가능한 협업 보기" })).toBeNull();
  });

  it("고른 Agent 가 있으면 가능한 협업으로 넘어간다", () => {
    workspace.current = makeWorkspace({ agents: ["bank-a"] });
    render(<DiagnosisPage />);

    expect(screen.getByRole("link", { name: "가능한 협업 보기" })).toHaveAttribute(
      "href",
      "/session/session-1/works",
    );
  });

  // 실행 중에 볼 것을 고르는 단계에 두면 화면이 무거워진다
  it("활동 패널을 두지 않는다", () => {
    render(<DiagnosisPage />);

    expect(screen.queryByText("활동 패널")).toBeNull();
  });
});

describe("② 가능한 협업", () => {
  beforeEach(() => {
    push.mockReset();
    workspace.current = makeWorkspace({ agents: ["bank-a", "bank-b"] });
  });

  it("고른 조합으로 성립하는 협업과 내 Agent 를 함께 보여준다", () => {
    render(<WorksPage />);

    expect(screen.getByRole("region", { name: "가능한 협업" })).toBeVisible();
    expect(screen.getByText(/내 Workspace 의 Agent/)).toBeVisible();
  });

  it("미리보기를 고르면 그 협업으로 승인 화면에 간다", () => {
    render(<WorksPage />);

    fireEvent.click(screen.getAllByRole("button", { name: "협업 미리보기" })[0]);

    expect(workspace.current.preview).toHaveBeenCalledWith("account_transfer");
    expect(push).toHaveBeenCalledWith("/session/session-1/consent");
  });

  it("Agent 를 더 고르러 돌아갈 수 있다", () => {
    render(<WorksPage />);

    expect(screen.getByRole("link", { name: "Agent 더 고르기" })).toHaveAttribute(
      "href",
      "/session/session-1/diagnosis",
    );
  });
});

describe("③ 미리보기·승인", () => {
  beforeEach(() => {
    push.mockReset();
    workspace.current = makeWorkspace();
  });

  // 주소로 직접 열었는데 고른 협업이 없을 수 있다 — 빈 화면 대신 무엇을 해야 하는지 말한다
  it("고른 협업이 없으면 무엇을 해야 하는지 알린다", () => {
    render(<ConsentPage />);

    expect(screen.getByText(/가능한 협업에서 하나를 고르세요/)).toBeVisible();
  });
});

describe("④ 실행", () => {
  beforeEach(() => {
    push.mockReset();
    workspace.current = makeWorkspace({ dispatched: true });
  });

  // 지금 무슨 일이 일어나는지가 이 단계의 전부다 — 활동 패널은 여기에 있다
  it("주고받은 내용과 활동 패널을 함께 둔다", () => {
    render(<RunPage />);

    expect(screen.getByRole("region", { name: "협업 실행" })).toBeVisible();
    expect(screen.getByText("활동 패널")).toBeVisible();
  });

  it("끝나기 전에는 결과로 가는 길을 두지 않는다", () => {
    render(<RunPage />);

    expect(screen.queryByRole("link", { name: "결과 보기" })).toBeNull();
  });

  it("끝나면 결과로 갈 수 있다", () => {
    workspace.current = makeWorkspace({ dispatched: true, finished: true });
    render(<RunPage />);

    expect(screen.getByRole("link", { name: "결과 보기" })).toHaveAttribute(
      "href",
      "/session/session-1/result",
    );
  });
});

describe("⑤ 결과·기록", () => {
  beforeEach(() => {
    push.mockReset();
    workspace.current = makeWorkspace({
      dispatched: true,
      finished: true,
      state: { ...makeWorkspace().state, works },
    });
  });

  it("실제로 바뀐 것과 질문할 자리를 함께 둔다", () => {
    render(<ResultPage />);

    const summary = screen.getByRole("region", { name: "협업 결과" });
    expect(within(summary).getByText("기관 위임 완료")).toBeVisible();
    expect(within(summary).getAllByText("허브에 질문")[0]).toBeVisible();
  });
});
