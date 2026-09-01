import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import inboxInputRequiredFixture from "@/fixtures/inbox-input-required.json";
import worksAwaitingInputFixture from "@/fixtures/works-awaiting-input.json";
import { ApiError, askBrain, getConsentCard, getDiagnosis, getInbox, getSession, grantConsent, listWorks, resumeWork, runDiagnosis } from "@/lib/api";
import { clearSessionId, saveSessionId } from "@/lib/session-storage";
import type { ConsentStep, DiagnosisResponse, InboxItem, SessionInfo, Work } from "@/types/api";

import SessionWorkspace from "./SessionWorkspace";

const push = vi.fn();
let streamedEvents: import("@/types/api").AuditEvent[] = [];

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    getSession: vi.fn(),
    getDiagnosis: vi.fn(),
    runDiagnosis: vi.fn(),
    getConsentCard: vi.fn(),
    getInbox: vi.fn(),
    listWorks: vi.fn(),
    askBrain: vi.fn(),
    grantConsent: vi.fn(),
    resumeWork: vi.fn(),
  };
});
vi.mock("@/lib/session-storage", () => ({
  clearSessionId: vi.fn(),
  saveSessionId: vi.fn(),
}));
vi.mock("@/lib/useEvents", () => ({
  useEvents: () => ({ events: streamedEvents, connected: true }),
}));

// jsdom 에는 scrollIntoView 가 없다 — 인박스 항목을 누르면 Inbox 가 그것을 부른다
Element.prototype.scrollIntoView = vi.fn();

const reliefClaimStep: ConsentStep = {
  step_id: "relief_claim",
  capability: "file_relief_claim",
  capability_name: "피해구제 신청 접수",
  binding: "resolved",
  agent_id: "bank-a",
  agent_name: "은행A (주거래·송금 은행)",
  role: null,
  reason: "피해구제 신청의 법정 접수처다",
  fields: ["victim_name"],
};

const session: SessionInfo = {
  session_id: "session-1",
  created_at: "2026-08-25T14:00:00",
  llm_calls_remaining: 8,
  profile: {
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
  },
};

const diagnosis: DiagnosisResponse = {
  card: {
    suspicious: false,
    transaction: null,
    signals: [],
    baseline: {
      withdrawal_max_krw: 650_000,
      withdrawal_median_krw: 180_000,
      reviewed_count: 8,
      period: session.profile.period,
    },
    confidence: "low",
    summary: "이상거래 없음 — 최근 출금 8건이 평소 패턴 안에 있다",
    workflow_id: null,
  },
  work: null,
};

describe("세션 작업 공간", () => {
  const diagnosisWork = {
    id: "diagnosis-1", session_id: "session-1", kind: "diagnosis" as const, title: "진단",
    status: "diagnosed" as const, agent_id: null, due_at: null, detail: {},
    created_at: "2026-08-25T14:00:00", updated_at: "2026-08-25T14:00:00",
    workflow_id: "fraud_emergency", result_type: null, status_label: "진단됨",
  };

  beforeEach(() => {
    streamedEvents = [];
    push.mockReset();
    vi.mocked(getSession).mockReset();
    vi.mocked(getDiagnosis).mockReset();
    vi.mocked(runDiagnosis).mockReset();
    vi.mocked(getConsentCard).mockReset().mockResolvedValue({
      workflow_id: "fraud_emergency", title: "보이스피싱 긴급 대응", steps: [], skipped: [],
      scope: { workflow_id: "fraud_emergency", steps: [] }, fraud_types: {},
    });
    vi.mocked(getInbox).mockReset().mockResolvedValue([]);
    vi.mocked(listWorks).mockReset().mockResolvedValue([]);
    vi.mocked(askBrain).mockReset();
    vi.mocked(grantConsent).mockReset();
    vi.mocked(resumeWork).mockReset();
    vi.mocked(clearSessionId).mockReset();
    vi.mocked(saveSessionId).mockReset();
    vi.mocked(getSession).mockResolvedValue(session);
  });

  it("저장된 진단이 없으면 진단을 한 번 실행해 작업 공간을 연다", async () => {
    vi.mocked(getDiagnosis).mockRejectedValue(
      new ApiError(404, "diagnosis_not_found", "진단이 없다"),
    );
    vi.mocked(runDiagnosis).mockResolvedValue(diagnosis);

    render(<SessionWorkspace sessionId="session-1" />);

    expect(await screen.findByRole("heading", { name: /이상거래 없음/ })).toBeVisible();
    expect(runDiagnosis).toHaveBeenCalledOnce();
    expect(runDiagnosis).toHaveBeenCalledWith("session-1");
    expect(saveSessionId).toHaveBeenCalledWith("session-1");
    await waitFor(() => expect(getSession).toHaveBeenCalledOnce());
  });

  it("서버에 없는 세션이면 저장값을 지우고 랜딩으로 이동한다", async () => {
    vi.mocked(getSession).mockRejectedValue(new ApiError(404, "not_found", "세션이 없다"));

    render(<SessionWorkspace sessionId="missing" />);

    await waitFor(() => expect(clearSessionId).toHaveBeenCalledOnce());
    expect(push).toHaveBeenCalledWith("/");
    expect(getDiagnosis).not.toHaveBeenCalled();
    expect(runDiagnosis).not.toHaveBeenCalled();
  });

  it("URL의 세션 ID가 바뀌면 새 세션을 불러온다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    const { rerender } = render(<SessionWorkspace sessionId="session-1" />);
    await screen.findByText("은행A");

    vi.mocked(getSession).mockResolvedValue({
      ...session,
      session_id: "session-2",
      profile: { ...session.profile, institution_name: "은행B" },
    });
    rerender(<SessionWorkspace sessionId="session-2" />);

    expect(await screen.findByText("은행B")).toBeVisible();
    expect(getSession).toHaveBeenCalledTimes(2);
    expect(getSession).toHaveBeenLastCalledWith("session-2");
    expect(saveSessionId).toHaveBeenLastCalledWith("session-2");
  });

  it("서버 inbox와 delegation Work로 새로고침 후 승인 단계를 복구한다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue({ ...diagnosis, work: {
      id: "diagnosis-1", session_id: "session-1", kind: "diagnosis", title: "진단",
      status: "diagnosed", agent_id: null, due_at: null, detail: {},
      created_at: "2026-08-25T14:00:00", updated_at: "2026-08-25T14:00:00",
      workflow_id: "fraud_emergency", result_type: null, status_label: "진단됨",
    }});
    vi.mocked(getInbox).mockResolvedValue([{ type: "mandate", title: "위임장 승인" }]);
    vi.mocked(getConsentCard).mockResolvedValue({
      workflow_id: "fraud_emergency", title: "보이스피싱 긴급 대응", steps: [reliefClaimStep],
      skipped: [], scope: { workflow_id: "fraud_emergency", steps: [reliefClaimStep] },
      fraud_types: {},
    });

    render(<SessionWorkspace sessionId="session-1" />);

    expect(await screen.findByText("승인됨")).toBeVisible();
    expect(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" })).toBeVisible();
  });

  it("활성 위임장 직후 inbox가 비어도 동의 승인 상태를 유지한다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue({ ...diagnosis, work: {
      id: "diagnosis-1", session_id: "session-1", kind: "diagnosis", title: "진단",
      status: "diagnosed", agent_id: null, due_at: null, detail: {},
      created_at: "2026-08-25T14:00:00", updated_at: "2026-08-25T14:00:00",
      workflow_id: "fraud_emergency", result_type: null, status_label: "진단됨",
    }});

    render(<SessionWorkspace sessionId="session-1" />);

    expect(await screen.findByText("승인됨")).toBeVisible();
  });

  it("SSE Work 이벤트를 받으면 Work와 인박스를 다시 불러온다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    const { rerender } = render(<SessionWorkspace sessionId="session-1" />);
    await screen.findByText("지금 필요한 판단이 없다");
    expect(listWorks).toHaveBeenCalledOnce();

    streamedEvents = [{
      id: 10, session_id: "session-1", occurred_at: "2026-08-25T14:02:00",
      actor: "hub", type: "work_updated", work_id: "police-1", detail: {},
    }];
    rerender(<SessionWorkspace sessionId="session-1" />);

    await waitFor(() => expect(listWorks).toHaveBeenCalledTimes(2));
    expect(getInbox).toHaveBeenCalledTimes(2);
  });

  it("질문 기능이 503이어도 완료 요약은 그대로 유지한다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue({ ...diagnosis, work: {
      id: "diagnosis-1", session_id: "session-1", kind: "diagnosis", title: "진단",
      status: "diagnosed", agent_id: null, due_at: null, detail: {},
      created_at: "2026-08-25T14:00:00", updated_at: "2026-08-25T14:00:00",
      workflow_id: "fraud_emergency", result_type: null, status_label: "진단됨",
    }});
    vi.mocked(listWorks).mockResolvedValue([{
      id: "delegation-1", session_id: "session-1", kind: "delegation", title: "피해구제 접수",
      status: "filed", agent_id: "bank-a", due_at: null, detail: { receipt_number: "BA-DEMO-001" },
      created_at: "2026-08-25T14:00:00", updated_at: "2026-08-25T14:01:00",
      workflow_id: "fraud_emergency", result_type: null, status_label: "접수됨",
    }]);
    vi.mocked(askBrain).mockRejectedValue(new ApiError(503, "brain_unavailable", "키 없음"));

    render(<SessionWorkspace sessionId="session-1" />);

    expect(await screen.findByRole("heading", { name: "긴급 대응 실행 완료" })).toBeVisible();
    fireEvent.change(screen.getByRole("textbox", { name: "허브에 질문" }), { target: { value: "상태는?" } });
    fireEvent.click(screen.getByRole("button", { name: "질문 보내기" }));

    expect(await screen.findByText(/API 키가 없어 질문 기능만 꺼져 있습니다/)).toBeVisible();
    expect(screen.getByRole("heading", { name: "긴급 대응 실행 완료" })).toBeVisible();
  });

  it("동의를 승인하면 화면이 문구를 조립하지 않고 서버 인박스를 다시 읽는다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue({ ...diagnosis, work: diagnosisWork });
    vi.mocked(getInbox).mockResolvedValue([{ type: "consent", title: "긴급 대응 착수 동의" }]);
    vi.mocked(getConsentCard).mockResolvedValue({
      workflow_id: "fraud_emergency", title: "보이스피싱 긴급 대응", steps: [reliefClaimStep],
      skipped: [], scope: { workflow_id: "fraud_emergency", steps: [reliefClaimStep] },
      fraud_types: { prosecutor_impersonation: { label: "검사 사칭", statement: "검사를 사칭한 전화를 받았다" } },
    });
    vi.mocked(grantConsent).mockResolvedValue({
      id: "consent-1", session_id: "session-1", fraud_type: "prosecutor_impersonation",
      scope: { workflow_id: "fraud_emergency", steps: [reliefClaimStep] },
      granted_at: "2026-08-25T14:01:00", revoked_at: null,
    });

    render(<SessionWorkspace sessionId="session-1" />);
    fireEvent.click(await screen.findByRole("radio", { name: /검사 사칭/ }));

    vi.mocked(getInbox).mockResolvedValue([{ type: "mandate", title: "기관 신청 제출 위임장 승인" }]);
    fireEvent.click(screen.getByRole("button", { name: "동의하고 대응 시작" }));

    await waitFor(() => expect(getInbox).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { name: "위임장 승인하고 신청 제출" })).toBeVisible();
  });

  it("위임이 끝나기 전에도 대응 플랜과 질문 입력을 쓸 수 있다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue({ ...diagnosis, work: diagnosisWork });

    render(<SessionWorkspace sessionId="session-1" />);

    expect(await screen.findByRole("button", { name: "대응 플랜 보기" })).toBeVisible();
    expect(screen.getByRole("textbox", { name: "허브에 질문" })).toBeVisible();
    expect(screen.queryByRole("heading", { name: /긴급 대응 실행/ })).not.toBeInTheDocument();
  });

  it("추가 확인 인박스 항목을 누르면 입력 없는 승인 카드를 열고 승인은 같은 task 재개로 보낸다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue({ ...diagnosis, work: diagnosisWork });
    vi.mocked(getInbox).mockResolvedValue(inboxInputRequiredFixture.items as unknown as InboxItem[]);
    vi.mocked(listWorks).mockResolvedValue(worksAwaitingInputFixture.items as unknown as Work[]);
    vi.mocked(resumeWork).mockResolvedValue({ started: true, work_id: "7eb4d7bb52344af1931c8c782d6d13e5" });

    render(<SessionWorkspace sessionId="session-1" />);

    fireEvent.click(await screen.findByRole("button", { name: /명의도용 차단 등록/ }));

    expect(await screen.findByRole("heading", { name: "기관이 추가 확인을 요청했습니다" })).toBeVisible();
    expect(screen.getByText("address")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "추가 제공에 동의" }));

    await waitFor(() => expect(resumeWork).toHaveBeenCalledWith(
      "session-1", "7eb4d7bb52344af1931c8c782d6d13e5", true,
    ));
  });
});
