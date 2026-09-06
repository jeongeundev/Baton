import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import consentCardFixture from "@/fixtures/consent-card.json";
import diagnosisFixture from "@/fixtures/diagnosis.json";
import dispatchStartedFixture from "@/fixtures/dispatch-started.json";
import journeyFixture from "@/fixtures/events.json";
import networkFixture from "@/fixtures/network-after-registration.json";
import grantedConsentFixture from "@/fixtures/granted-consent.json";
import inboxCompletedFixture from "@/fixtures/inbox-completed.json";
import inboxConsentFixture from "@/fixtures/inbox-consent.json";
import inboxInputRequiredFixture from "@/fixtures/inbox-input-required.json";
import inboxMandateFixture from "@/fixtures/inbox-mandate.json";
import issuedMandateFixture from "@/fixtures/issued-mandate.json";
import sessionFixture from "@/fixtures/session.json";
import transferConsentCardFixture from "@/fixtures/transfer-consent-card.json";
import transferDispatchStartedFixture from "@/fixtures/transfer-dispatch-started.json";
import transferEventsFixture from "@/fixtures/transfer-events.json";
import transferGrantedConsentFixture from "@/fixtures/transfer-granted-consent.json";
import transferIssuedMandateFixture from "@/fixtures/transfer-issued-mandate.json";
import transferWorksCompletedFixture from "@/fixtures/transfer-works-completed.json";
import worksAwaitingInputFixture from "@/fixtures/works-awaiting-input.json";
import worksCompletedFixture from "@/fixtures/works-completed.json";
import { ApiError, askBrain, getConsentCard, getDiagnosis, getInbox, getNetwork, getSession, grantConsent, issueMandate, listWorks, resumeWork, runDiagnosis, startDispatch } from "@/lib/api";
import { clearSessionId, saveSessionId } from "@/lib/session-storage";
import type { AuditEvent, ConsentCard as ConsentCardData, DiagnosisResponse, FraudDiagnosisCard, GrantedConsent, InboxItem, InputRequiredInboxItem, IssuedMandate, Network, SessionInfo, Work } from "@/types/api";

import SessionWorkspace from "./SessionWorkspace";

const push = vi.fn();
let streamedEvents: AuditEvent[] = [];

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));
vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    getSession: vi.fn(),
    getNetwork: vi.fn(),
    getDiagnosis: vi.fn(),
    runDiagnosis: vi.fn(),
    getConsentCard: vi.fn(),
    getInbox: vi.fn(),
    listWorks: vi.fn(),
    askBrain: vi.fn(),
    grantConsent: vi.fn(),
    issueMandate: vi.fn(),
    startDispatch: vi.fn(),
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

// step 0 이 심사자 여정을 실제로 돌며 캡처한 서버 응답이다 — 화면 여정은 이 응답들 위에서만 돈다
const session = sessionFixture as unknown as SessionInfo;
const sessionId = session.session_id;
const diagnosed = diagnosisFixture as unknown as DiagnosisResponse;
const fraud = diagnosed.cards.find((item) => item.card.workflow_id === "fraud_emergency")!;
// 이 파일의 시나리오는 사기 업무 한 장을 따라간다 — 카드가 여러 장인 경우는 전용 테스트가 다룬다
const diagnosis: DiagnosisResponse = { cards: [fraud] };
const fraudCard = fraud.card as FraudDiagnosisCard;
const consentCard = consentCardFixture as unknown as ConsentCardData;
const grantedConsent = grantedConsentFixture as unknown as GrantedConsent;
const issuedMandate = issuedMandateFixture as unknown as IssuedMandate;
const journey = journeyFixture as unknown as AuditEvent[];
const awaitingInputWorks = worksAwaitingInputFixture.items as unknown as Work[];
const completedWorks = worksCompletedFixture.items as unknown as Work[];
const inboxConsent = inboxConsentFixture.items as unknown as InboxItem[];
const inboxMandate = inboxMandateFixture.items as unknown as InboxItem[];
const inboxInputRequired = inboxInputRequiredFixture.items as unknown as InboxItem[];
const inputRequired = inboxInputRequired.find(
  (item): item is InputRequiredInboxItem => item.type === "input_required",
)!;
const inboxCompleted = inboxCompletedFixture.items as unknown as InboxItem[];
// 위임장 발급 직후의 인박스 — 서버는 승인된 항목을 지운다
const inboxAfterMandate = inboxMandate.filter((item) => item.type !== "mandate");
const worksBeforeDispatch = awaitingInputWorks.filter((item) => item.kind !== "delegation" && item.kind !== "deadline");
const filedWork = completedWorks.find((item) => item.kind === "delegation" && item.detail.receipt_number)!;
const receiptedWorks = completedWorks.filter(
  (item) => item.kind === "delegation" && typeof item.detail.receipt_number === "string",
);

// 두 번째 workflow(계좌이동) — 사기 여정과 세션이 다르므로 진단만 같은 파일을 공유한다
const transferDiagnosis = diagnosed;
const transfer = diagnosed.cards.find((item) => item.card.workflow_id === "account_transfer")!;
const transferConsentCard = transferConsentCardFixture as unknown as ConsentCardData;
const transferGrantedConsent = transferGrantedConsentFixture as unknown as GrantedConsent;
const transferIssuedMandate = transferIssuedMandateFixture as unknown as IssuedMandate;
const transferEvents = transferEventsFixture as unknown as AuditEvent[];
const transferWorks = transferWorksCompletedFixture.items as unknown as Work[];
// 계좌이동은 사용자가 직접 할 일(경찰 신고)을 선언하지 않는다 — 서버 인박스에서 그 항목이 빠진 모습이다
const transferInboxMandate = inboxMandate.filter((item) => item.type === "mandate");

// credit-guard 까지 등록된 네트워크다 — 두 협업 모두 맡을 Agent 가 있는 상태에서 여정을 돈다
const network = networkFixture as unknown as Network;
const agentNames = new Map(network.agents.map((agent) => [agent.id, agent.name]));
const FRAUD_AGENTS = ["bank-a", "fss-relief", "credit-guard", "bank-b"];
const TRANSFER_AGENTS = ["bank-a", "bank-b"];

// ① Agent 선택 — 협업은 내가 고른 조합 위에서만 성립한다
async function pickAgents(agentIds: string[]): Promise<void> {
  for (const agentId of agentIds) {
    const card = await screen.findByRole("article", { name: agentNames.get(agentId)! });
    fireEvent.click(within(card).getByRole("button", { name: "내 Workspace 에 추가" }));
  }
}

// ② 가능한 협업 — 조합이 모든 역할을 채운 협업만 미리보기로 넘어간다
async function openPreview(workflowTitle: string): Promise<void> {
  const card = await screen.findByRole("article", { name: workflowTitle });
  fireEvent.click(within(card).getByRole("button", { name: "협업 미리보기" }));
}

// ①에서 ②로 넘어가는 것은 사용자의 클릭이다 — 하나 고를 때마다 화면이 튀지 않는다
async function seeCollaborations(): Promise<void> {
  fireEvent.click(await screen.findByRole("button", { name: "가능한 협업 보기" }));
}

async function enterPreview(agentIds: string[], workflowTitle: string): Promise<void> {
  await pickAgents(agentIds);
  await seeCollaborations();
  await openPreview(workflowTitle);
}

const FRAUD_COLLABORATION = "보이스피싱 긴급 대응";
const TRANSFER_COLLABORATION = "자동이체 출금계좌 이동";

const indexOfType = (type: string) => journey.findIndex((event) => event.type === type);
const through = (type: string) => journey.slice(0, indexOfType(type) + 1);
const before = (type: string) => journey.slice(0, indexOfType(type));

describe("세션 작업 공간", () => {
  beforeEach(() => {
    localStorage.clear();
    streamedEvents = [];
    push.mockReset();
    vi.mocked(getNetwork).mockReset().mockResolvedValue(network);
    vi.mocked(getSession).mockReset().mockResolvedValue(session);
    vi.mocked(getDiagnosis).mockReset();
    vi.mocked(runDiagnosis).mockReset();
    vi.mocked(getConsentCard).mockReset().mockResolvedValue(consentCard);
    vi.mocked(getInbox).mockReset().mockResolvedValue([]);
    vi.mocked(listWorks).mockReset().mockResolvedValue([]);
    vi.mocked(askBrain).mockReset();
    vi.mocked(grantConsent).mockReset();
    vi.mocked(issueMandate).mockReset();
    vi.mocked(startDispatch).mockReset();
    vi.mocked(resumeWork).mockReset();
    vi.mocked(clearSessionId).mockReset();
    vi.mocked(saveSessionId).mockReset();
  });

  it("저장된 진단이 없으면 진단을 한 번 실행해 작업 공간을 연다", async () => {
    vi.mocked(getDiagnosis).mockRejectedValue(
      new ApiError(404, "diagnosis_not_found", "진단이 없다"),
    );
    vi.mocked(runDiagnosis).mockResolvedValue(diagnosis);

    render(<SessionWorkspace sessionId={sessionId} />);
    await pickAgents(FRAUD_AGENTS);
    await seeCollaborations();

    expect(await screen.findByRole("heading", { name: fraud.card.title })).toBeVisible();
    expect(runDiagnosis).toHaveBeenCalledOnce();
    expect(runDiagnosis).toHaveBeenCalledWith(sessionId);
    expect(saveSessionId).toHaveBeenCalledWith(sessionId);
    await waitFor(() => expect(getSession).toHaveBeenCalledOnce());
  });

  it("Agent 를 고르기 전에는 협업도 동의 범위도 부르지 않는다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    vi.mocked(getInbox).mockResolvedValue(inboxConsent);

    render(<SessionWorkspace sessionId={sessionId} />);

    // 첫 화면은 "내 Workspace 에 넣을 Agent" 다 — 업무 목록이 아니다
    expect(await screen.findByRole("region", { name: "Agent 선택" })).toBeVisible();
    expect(screen.queryByRole("region", { name: "가능한 협업" })).not.toBeInTheDocument();
    expect(getConsentCard).not.toHaveBeenCalled();
  });

  it("고른 조합이 모든 역할을 채우면 그 협업의 동의 범위를 불러온다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    vi.mocked(getInbox).mockResolvedValue(inboxConsent);

    render(<SessionWorkspace sessionId={sessionId} />);
    await enterPreview(FRAUD_AGENTS, FRAUD_COLLABORATION);

    expect(await screen.findByRole("button", { name: "이 구성으로 동의" })).toBeVisible();
    expect(getConsentCard).toHaveBeenCalledWith(sessionId, fraud.card.workflow_id);
  });

  it("한 조합으로 두 협업이 성립하면 고른 협업의 동의 범위만 불러온다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(transferDiagnosis);
    vi.mocked(getConsentCard).mockResolvedValue(transferConsentCard);

    render(<SessionWorkspace sessionId={sessionId} />);
    await pickAgents(FRAUD_AGENTS);
    await seeCollaborations();

    expect(await screen.findByRole("article", { name: TRANSFER_COLLABORATION })).toBeVisible();
    expect(screen.getByRole("article", { name: FRAUD_COLLABORATION })).toBeVisible();
    expect(getConsentCard).not.toHaveBeenCalled();

    await openPreview(TRANSFER_COLLABORATION);

    await waitFor(() => expect(getConsentCard).toHaveBeenCalledWith(sessionId, "account_transfer"));
    // 동의 범위를 아는 곳은 한 군데다 — 부모와 카드가 각자 부르면 같은 요청이 두 번 나간다
    expect(getConsentCard).toHaveBeenCalledOnce();
  });

  it("고른 조합으로 지금 성립하는 협업이 없으면 그렇게 알린다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue({ cards: [] });

    render(<SessionWorkspace sessionId={sessionId} />);
    await pickAgents(TRANSFER_AGENTS);
    await seeCollaborations();

    const card = await screen.findByRole("article", { name: TRANSFER_COLLABORATION });
    expect(within(card).getByText(/지금 이 계좌에서는 해당하는 건이 없습니다/)).toBeVisible();
    expect(within(card).queryByRole("button", { name: "협업 미리보기" })).not.toBeInTheDocument();
    expect(getConsentCard).not.toHaveBeenCalled();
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
    const { rerender } = render(<SessionWorkspace sessionId={sessionId} />);
    await screen.findByText(session.profile.institution_name);

    // 두 번째 세션은 여정에 없다 — 실제 응답에서 파생시킨다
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

  it("서버 inbox와 감사 기록으로 새로고침 후 승인 단계를 복구한다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    vi.mocked(getInbox).mockResolvedValue(inboxMandate);
    // 무엇에 동의했는지는 화면 상태가 아니라 서버가 남긴 동의 기록이 안다
    streamedEvents = through("consent_granted");

    render(<SessionWorkspace sessionId={sessionId} />);

    // 위임장 카드는 동의 카드가 범위를 올려준 다음 렌더에 뜬다 — 기다렸다 찾는다
    expect(await screen.findByText("승인됨")).toBeVisible();
    expect(await screen.findByRole("button", { name: "위임장 승인하고 신청 제출" })).toBeVisible();
  });

  it("카드가 여러 장인 세션을 새로고침해도 진행 중이던 업무를 감사 이벤트에서 되찾는다", async () => {
    // 무엇을 골랐는지는 화면 상태라 새로고침으로 사라진다 — 서버가 남긴 동의 기록만이 그것을 안다
    vi.mocked(getDiagnosis).mockResolvedValue(transferDiagnosis);
    vi.mocked(getConsentCard).mockResolvedValue(transferConsentCard);
    vi.mocked(getInbox).mockResolvedValue(transferInboxMandate);
    streamedEvents = transferEvents;

    render(<SessionWorkspace sessionId={sessionId} />);

    // "승인됨" 은 동의 범위와 무관하게 인박스만 보고 뜬다 — 되찾았다는 증거는 위임장 카드다
    expect(await screen.findByRole("button", { name: "위임장 승인하고 신청 제출" })).toBeVisible();
    expect(screen.getByText("승인됨")).toBeVisible();
    expect(getConsentCard).toHaveBeenCalledWith(sessionId, transfer.card.workflow_id);
    expect(screen.queryByRole("region", { name: "가능한 협업" })).not.toBeInTheDocument();
  });

  it("활성 위임장 직후 inbox가 비어도 동의 승인 상태를 유지한다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    streamedEvents = through("mandate_issued");

    render(<SessionWorkspace sessionId={sessionId} />);

    expect(await screen.findByText("승인됨")).toBeVisible();
  });

  it("SSE Work 이벤트를 받으면 Work와 인박스를 다시 불러온다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    const { rerender } = render(<SessionWorkspace sessionId={sessionId} />);
    await screen.findByText("지금 필요한 판단이 없다");
    expect(listWorks).toHaveBeenCalledOnce();

    streamedEvents = through("work_updated");
    rerender(<SessionWorkspace sessionId={sessionId} />);

    await waitFor(() => expect(listWorks).toHaveBeenCalledTimes(2));
    expect(getInbox).toHaveBeenCalledTimes(2);
  });

  it("질문 기능이 503이어도 완료 요약은 그대로 유지한다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    vi.mocked(listWorks).mockResolvedValue([filedWork]);
    vi.mocked(askBrain).mockRejectedValue(new ApiError(503, "brain_unavailable", "키 없음"));

    render(<SessionWorkspace sessionId={sessionId} />);

    expect(await screen.findByRole("heading", { name: "기관 위임 완료" })).toBeVisible();
    fireEvent.change(screen.getByRole("textbox", { name: "허브에 질문" }), { target: { value: "상태는?" } });
    fireEvent.click(screen.getByRole("button", { name: "질문 보내기" }));

    expect(await screen.findByText(/API 키가 없어 질문 기능만 꺼져 있습니다/)).toBeVisible();
    expect(screen.getByRole("heading", { name: "기관 위임 완료" })).toBeVisible();
  });

  it("동의를 승인하면 화면이 문구를 조립하지 않고 서버 인박스를 다시 읽는다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    vi.mocked(getInbox).mockResolvedValue(inboxConsent);
    vi.mocked(grantConsent).mockResolvedValue(grantedConsent);

    render(<SessionWorkspace sessionId={sessionId} />);
    await enterPreview(FRAUD_AGENTS, FRAUD_COLLABORATION);
    fireEvent.click(await screen.findByRole("radio", { name: /검찰·수사기관 사칭/ }));

    vi.mocked(getInbox).mockResolvedValue(inboxMandate);
    fireEvent.click(screen.getByRole("button", { name: "이 구성으로 동의" }));

    await waitFor(() => expect(getInbox).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { name: "위임장 승인하고 신청 제출" })).toBeVisible();
  });

  it("위임이 끝나기 전에는 결과 단계를 열지 않는다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);

    render(<SessionWorkspace sessionId={sessionId} />);
    await pickAgents(FRAUD_AGENTS);
    await seeCollaborations();

    expect(await screen.findByRole("region", { name: "가능한 협업" })).toBeVisible();
    expect(screen.queryByRole("textbox", { name: "허브에 질문" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "기관 위임 완료" })).not.toBeInTheDocument();
  });

  it("추가 확인 인박스 항목을 누르면 입력 없는 승인 카드를 열고 승인은 같은 task 재개로 보낸다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    vi.mocked(getInbox).mockResolvedValue(inboxInputRequired);
    vi.mocked(listWorks).mockResolvedValue(awaitingInputWorks);
    vi.mocked(resumeWork).mockResolvedValue({ started: true, work_id: inputRequired.work_id });

    render(<SessionWorkspace sessionId={sessionId} />);

    fireEvent.click(await screen.findByRole("button", { name: /명의도용 차단 등록/ }));

    expect(await screen.findByRole("heading", { name: "기관이 추가 확인을 요청했습니다" })).toBeVisible();
    expect(screen.getByText("address")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "추가 제공에 동의" }));

    await waitFor(() => expect(resumeWork).toHaveBeenCalledWith(
      sessionId, inputRequired.work_id, true,
    ));
  });

  // 서버 응답만으로 심사자 여정 한 판이 화면에서 끝까지 도는지 본다 — 이 테스트가 통과해야
  // "web 테스트는 초록불인데 화면은 크래시한다"가 다시 성립하지 않는다
  it("픽스처만으로 진단부터 완료까지 심사자 여정이 화면에서 이어진다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(diagnosis);
    vi.mocked(getInbox).mockResolvedValue(inboxConsent);
    vi.mocked(listWorks).mockResolvedValue([fraud.work!]);
    vi.mocked(grantConsent).mockResolvedValue(grantedConsent);
    vi.mocked(issueMandate).mockResolvedValue(issuedMandate);
    vi.mocked(startDispatch).mockResolvedValue(dispatchStartedFixture);
    vi.mocked(resumeWork).mockResolvedValue({ started: true, work_id: inputRequired.work_id });

    const { rerender } = render(<SessionWorkspace sessionId={sessionId} />);

    // ⓪ Agent 선택 — 협업은 고정된 업무 목록이 아니라 내가 고른 조합에서 나온다
    await pickAgents(FRAUD_AGENTS);
    await seeCollaborations();
    const collaboration = await screen.findByRole("article", { name: FRAUD_COLLABORATION });
    for (const step of consentCard.steps) {
      expect(within(collaboration).getByText(step.capability_name)).toBeVisible();
    }

    // ① 진단 — 묻기 전에 발견한 이상거래가 요약과 함께 열린다
    expect(await screen.findByRole("heading", { name: fraud.card.title })).toBeVisible();
    expect(screen.getByText(fraud.card.summary)).toBeVisible();
    expect(screen.getByText(`${fraudCard.transaction!.amount_krw.toLocaleString("ko-KR")}원`)).toBeVisible();
    expect(screen.getByText(fraudCard.signals[0].label)).toBeVisible();

    // ② 역할 기반 동의 — 실행 중 확정되는 step 은 기관명이 아니라 역할로만 올라온다
    await openPreview(FRAUD_COLLABORATION);
    const suspend = consentCard.steps.find((step) => step.binding === "pending")!;
    await screen.findByRole("button", { name: "이 구성으로 동의" });
    for (const step of consentCard.steps) expect(screen.getByText(step.capability_name)).toBeVisible();
    expect(screen.getByText(suspend.role!)).toBeVisible();
    expect(screen.getByText("실행 중 인증 기관 자동 확정")).toBeVisible();

    // ③ 동의 승인 (승인 ①) — 화면은 문구를 만들지 않고 서버 인박스를 다시 읽는다
    fireEvent.click(screen.getByRole("radio", { name: /검찰·수사기관 사칭/ }));
    vi.mocked(getInbox).mockResolvedValue(inboxMandate);
    vi.mocked(listWorks).mockResolvedValue(worksBeforeDispatch);
    fireEvent.click(screen.getByRole("button", { name: "이 구성으로 동의" }));

    expect(await screen.findByRole("button", { name: "위임장 승인하고 신청 제출" })).toBeVisible();
    expect(grantConsent).toHaveBeenCalledWith(sessionId, fraud.card.workflow_id, grantedConsent.choice);

    // ④ 위임장 (승인 ②) — 위임 범위가 step 마다 문장이 되고, 승인이 실행을 시작시킨다
    expect(screen.getByText(`${consentCard.steps[0].agent_name}에게 ${consentCard.steps[0].capability_name} 수행을 허용`)).toBeVisible();
    expect(screen.getByText(`${suspend.role}에게 ${suspend.capability_name} 수행을 허용`)).toBeVisible();
    vi.mocked(getInbox).mockResolvedValue(inboxAfterMandate);
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));

    expect(await screen.findByText("선별된 기관에 신청을 제출하고 있습니다.")).toBeVisible();
    await waitFor(() => expect(startDispatch).toHaveBeenCalledWith(sessionId));

    // ⑤ 실행 — 웨이브 0 의 세 기관이 동시에 움직이는 것이 활동 패널에 쌓인다
    streamedEvents = through("input_requested");
    rerender(<SessionWorkspace sessionId={sessionId} />);

    const progress = () => screen.getByRole("region", { name: "기관별 진행" });
    const row = (agent: string) => within(progress()).getByText(agent).closest("div")!;
    await waitFor(() => expect(within(progress()).getByText("은행A")).toBeVisible());
    expect(within(row("은행A")).getByText("진행 중")).toBeVisible();
    expect(within(row("금감원 피해구제")).getByText("진행 중")).toBeVisible();
    expect(within(row("명의보호")).getByText("추가 확인 대기")).toBeVisible();
    expect(within(row("은행A")).getByText("웨이브 0")).toBeVisible();

    // ⑥ 발견 — 은행B 는 코드가 아니라 은행A 응답에서 나왔고, 접수번호가 바통처럼 넘어간다
    streamedEvents = before("consent_extended");
    vi.mocked(getInbox).mockResolvedValue(inboxInputRequired);
    vi.mocked(listWorks).mockResolvedValue(awaitingInputWorks);
    rerender(<SessionWorkspace sessionId={sessionId} />);

    const discovered = journey.find((event) => event.type === "agent_discovered")!;
    await waitFor(() => expect(within(progress()).getByText("은행B")).toBeVisible());
    expect(screen.getAllByText(
      `은행B — ${String(discovered.detail.bound_by).replace("from_reply:", "")} 응답값으로 실행 중 확정`,
    ).length).toBeGreaterThan(0);
    expect(within(progress()).getByText("은행A → 은행B 접수번호 중계")).toBeVisible();
    expect(within(progress()).getByText(String(filedWork.detail.receipt_number))).toBeVisible();

    // ⑦ input-required — 인박스에 판단이 도착하고, 카드에는 입력할 칸이 없다
    const waiting = inboxInputRequired.find((item) => item.type === "input_required")!;
    fireEvent.click(await screen.findByRole("button", { name: (name: string) => name.includes(waiting.title) }));

    const card = await screen.findByRole("region", { name: "기관이 추가 확인을 요청했습니다" });
    expect(within(card).getByText(waiting.needs.purpose)).toBeVisible();
    for (const field of waiting.needs.fields) expect(within(card).getByText(field)).toBeVisible();
    expect(within(card).queryByRole("textbox")).not.toBeInTheDocument();

    // ⑧ 추가 동의 — 승인은 새 요청이 아니라 멈춰 있던 Work 의 재개로 나간다
    vi.mocked(getInbox).mockResolvedValue(inboxCompleted);
    vi.mocked(listWorks).mockResolvedValue(completedWorks);
    fireEvent.click(within(card).getByRole("button", { name: "추가 제공에 동의" }));

    await waitFor(() => expect(resumeWork).toHaveBeenCalledWith(sessionId, waiting.work_id, true));

    // ⑨ 같은 A2A task 재개 — 요구와 재개가 같은 task id 를 이고 있음이 타임라인에서 읽힌다
    streamedEvents = journey;
    rerender(<SessionWorkspace sessionId={sessionId} />);

    const requested = journey.find((event) => event.type === "input_requested")!;
    const resumed = journey.find((event) => event.type === "task_resumed")!;
    expect(resumed.detail.a2a_task_id).toBe(requested.detail.a2a_task_id);
    const taskId = String(requested.detail.a2a_task_id);
    expect(await screen.findByText(new RegExp(`추가 요구 · A2A task ${taskId}$`))).toBeVisible();
    expect(screen.getByText(new RegExp(`같은 A2A task ${taskId} 재개$`))).toBeVisible();

    // ⑩ completed — 접수 기관 수와 접수번호가 완료 요약에 남고, 열려 있던 판단 카드는 닫힌다
    expect(await screen.findByRole("heading", { name: "기관 위임 완료" })).toBeVisible();
    expect(screen.getByText(`처리한 기관 ${new Set(receiptedWorks.map((item) => item.agent_id)).size}곳`)).toBeVisible();
    expect(screen.getByText(`접수번호 ${receiptedWorks.length}개`)).toBeVisible();
    for (const item of receiptedWorks) {
      expect(screen.getAllByText(String(item.detail.receipt_number)).length).toBeGreaterThan(0);
    }
    expect(screen.queryByRole("region", { name: "기관이 추가 확인을 요청했습니다" })).not.toBeInTheDocument();
  });

  // 두 번째 workflow 도 같은 화면 위에서 끝까지 도는지 본다 — 사기 여정 전용 장치가 남아 있으면
  // 여기서 걸린다. 픽스처는 test_web_contract 가 계좌이동 여정을 실제로 돌며 캡처한 것이다.
  it("픽스처만으로 계좌이동 여정이 화면에서 진단부터 완료까지 이어진다", async () => {
    vi.mocked(getDiagnosis).mockResolvedValue(transferDiagnosis);
    vi.mocked(getConsentCard).mockResolvedValue(transferConsentCard);
    vi.mocked(getInbox).mockResolvedValue(inboxConsent);
    vi.mocked(listWorks).mockResolvedValue(transferWorks.filter((item) => item.kind === "diagnosis"));
    vi.mocked(grantConsent).mockResolvedValue(transferGrantedConsent);
    vi.mocked(issueMandate).mockResolvedValue(transferIssuedMandate);
    vi.mocked(startDispatch).mockResolvedValue(transferDispatchStartedFixture);

    const { rerender } = render(<SessionWorkspace sessionId={sessionId} />);
    await pickAgents(TRANSFER_AGENTS);
    await seeCollaborations();

    // ① 진단 — 프로필 하나에서 성립한 업무가 두 장 모두 열리고, 고르기 전에는 동의를 부르지 않는다
    expect(await screen.findByRole("heading", { name: transfer.card.title })).toBeVisible();
    expect(screen.getByRole("heading", { name: fraud.card.title })).toBeVisible();
    expect(screen.getByText(transfer.card.summary)).toBeVisible();
    expect(getConsentCard).not.toHaveBeenCalled();

    // 사기 전용 상세(신호·기준선·거래)는 그 workflow 의 카드에만 있다
    const transferArticle = screen.getByRole("heading", { name: transfer.card.title }).closest("article")!;
    const fraudArticle = screen.getByRole("heading", { name: fraud.card.title }).closest("article")!;
    expect(transferArticle).not.toBe(fraudArticle);
    expect(within(fraudArticle).getByText("감지 신호")).toBeVisible();
    expect(within(transferArticle).queryByText("감지 신호")).not.toBeInTheDocument();
    expect(within(transferArticle).queryByText("평소 패턴 근거")).not.toBeInTheDocument();
    expect(within(transferArticle).queryByText(fraudCard.signals[0].label)).not.toBeInTheDocument();

    // ② 선택 — 고른 협업의 동의 범위만 불러온다. 은행A·은행B 만 고른 조합은 사기 협업의
    // 「명의도용 차단 등록」 역할을 채우지 못하므로 그쪽은 미리보기 버튼이 없다
    expect(
      within(screen.getByRole("article", { name: FRAUD_COLLABORATION }))
        .queryByRole("button", { name: "협업 미리보기" }),
    ).not.toBeInTheDocument();
    await openPreview(TRANSFER_COLLABORATION);

    expect(await screen.findByRole("button", { name: "이 구성으로 동의" })).toBeVisible();
    expect(getConsentCard).toHaveBeenCalledWith(sessionId, transfer.card.workflow_id);

    // ③ 선택지 없는 동의 — 물을 것을 선언하지 않은 workflow 라 라디오가 없고 바로 승인할 수 있다
    expect(transferConsentCard.choice).toBeNull();
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "이 구성으로 동의" })).toBeEnabled();
    for (const step of transferConsentCard.steps) {
      expect(screen.getByText(step.capability_name)).toBeVisible();
      expect(screen.getAllByText(step.agent_name!).length).toBeGreaterThan(0);
    }
    // 은행B 는 이름이 코드에 박힌 것이 아니라 그 능력을 광고해서 뽑혔다 — 위임 근거가 그렇게 말한다
    const register = transferConsentCard.steps.find((step) => step.step_id === "register")!;
    const basis = screen
      .getByText(`${register.step_id} · ${register.capability} · ${register.binding}`)
      .closest("details")!;
    // jsdom 은 summary 클릭으로 details 를 열지 않는다 — 펼친 상태를 직접 만든다
    basis.setAttribute("open", "");
    expect(within(basis).getByText(register.reason)).toBeVisible();

    vi.mocked(getInbox).mockResolvedValue(transferInboxMandate);
    fireEvent.click(screen.getByRole("button", { name: "이 구성으로 동의" }));

    // ④ 위임장 — 범위 문장이 계좌이동 step 두 개로 만들어진다
    expect(await screen.findByRole("button", { name: "위임장 승인하고 신청 제출" })).toBeVisible();
    expect(grantConsent).toHaveBeenCalledWith(sessionId, transfer.card.workflow_id, null);
    for (const step of transferConsentCard.steps) {
      expect(screen.getByText(`${step.agent_name}에게 ${step.capability_name} 수행을 허용`)).toBeVisible();
    }
    expect(Object.keys(transferIssuedMandate.grants)).toEqual(
      transferConsentCard.steps.map((step) => step.step_id),
    );

    vi.mocked(getInbox).mockResolvedValue([]);
    vi.mocked(listWorks).mockResolvedValue(transferWorks);
    fireEvent.click(screen.getByRole("button", { name: "위임장 승인하고 신청 제출" }));

    await waitFor(() => expect(startDispatch).toHaveBeenCalledWith(sessionId));

    // ⑤ 실행 — 활동 패널이 계좌이동 위임을 웨이브대로 그리고 접수번호가 바통처럼 넘어간다
    streamedEvents = transferEvents;
    rerender(<SessionWorkspace sessionId={sessionId} />);

    const progress = () => screen.getByRole("region", { name: "기관별 진행" });
    const row = (agent: string) => within(progress()).getByText(agent).closest("div")!;
    await waitFor(() => expect(within(progress()).getByText("은행B")).toBeVisible());
    expect(within(row("은행A")).getByText("웨이브 0")).toBeVisible();
    expect(within(row("은행B")).getByText("웨이브 1")).toBeVisible();
    expect(within(progress()).getByText("은행A → 은행B 접수번호 중계")).toBeVisible();

    // ⑥ 완료 — 두 기관의 접수번호가 완료 요약에 남는다
    expect(await screen.findByRole("heading", { name: "기관 위임 완료" })).toBeVisible();
    const transferReceipts = transferWorks.filter(
      (item) => item.kind === "delegation" && typeof item.detail.receipt_number === "string",
    );
    expect(transferReceipts).toHaveLength(2);
    expect(screen.getByText(`접수번호 ${transferReceipts.length}개`)).toBeVisible();
    for (const item of transferReceipts) {
      expect(screen.getAllByText(String(item.detail.receipt_number)).length).toBeGreaterThan(0);
    }
  });
});
