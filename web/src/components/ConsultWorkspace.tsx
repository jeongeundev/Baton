"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  ApiError,
  askConsult,
  getConsultThread,
  listAdvisors,
  matchConsult,
  openConsultThread,
} from "@/lib/api";
import type { ConsultAdvisor, ConsultMatch, ConsultThread, ConsultTurn } from "@/types/api";

import AdvisorPicker from "./AdvisorPicker";
import ConsultTurnView from "./ConsultTurnView";
import MatchPanel from "./MatchPanel";
import Spinner from "./Spinner";

// 예시는 입력창을 채우기만 한다 — 눌러도 저장된 답이 나오지 않고 다른 입력과 똑같이 호출된다
const EXAMPLES = [
  "해외여행에 좋은 신용카드를 찾고 싶어요. 연회비는 3만원 이하였으면 좋겠어요.",
  "카드값 대환에 쓸 대출을 알아보고 있어요. 2천만원 정도, 3년 안에 갚고 싶어요.",
  "1년 정도 묶어둘 목돈 3천만원을 어디에 넣으면 좋을까요?",
];

// 진입은 목록이 아니라 목적이다. 등록된 AI 가 수백 개가 되면 사용자가 어느 회사의 어떤 AI 가
// 무엇을 하는지 알고 고르는 일은 성립하지 않는다 — 고르는 일을 사용자에게 미루면 이 화면은
// AI 목록에 지나지 않는다. 목적을 받아 능력으로 좁히고, 사용자는 그 결과를 확인·조정한다.
export default function ConsultWorkspace({ sessionId }: { sessionId: string }) {
  const [advisors, setAdvisors] = useState<ConsultAdvisor[]>([]);
  const [match, setMatch] = useState<ConsultMatch | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [thread, setThread] = useState<ConsultThread | null>(null);
  const [turns, setTurns] = useState<ConsultTurn[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const streamEnd = useRef<HTMLDivElement>(null);

  const loadAdvisors = useCallback(
    async (capabilityId: string) => {
      const { items } = await listAdvisors(sessionId, capabilityId);
      setAdvisors(items);
    },
    [sessionId],
  );

  useEffect(() => {
    // 스레드가 없는 것은 오류가 아니라 첫 방문이다 — 목적 입력에서 시작한다
    getConsultThread(sessionId)
      .then((state) => {
        setThread(state.thread);
        setTurns(state.turns);
        setSelected(state.thread.agent_ids);
        return loadAdvisors(state.thread.capability_id);
      })
      .catch((failure: unknown) => {
        if (failure instanceof ApiError && failure.status === 404) return;
        setError(failure instanceof ApiError ? failure.reason : "상담 화면을 불러오지 못했습니다.");
      });
  }, [sessionId, loadAdvisors]);

  useEffect(() => {
    streamEnd.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns.length, match]);

  function fail(failure: unknown): void {
    setError(failure instanceof ApiError ? failure.reason : "요청을 처리하지 못했습니다.");
  }

  /** 첫 목적: 능력을 고르고 그 능력을 가진 기관을 추천받는다. 아직 아무 데도 나가지 않는다. */
  async function requestMatch(): Promise<void> {
    if (busy || message.trim() === "") return;
    setBusy(true);
    setError(null);
    try {
      const found = await matchConsult(sessionId, message);
      setMatch(found);
      setSelected(found.recommended.map((item) => item.agent_id));
    } catch (failure) {
      fail(failure);
    } finally {
      setBusy(false);
    }
  }

  /** 확인한 조합으로 스레드를 열고 첫 질의를 보낸다. */
  async function startThread(): Promise<void> {
    if (busy || match?.capability === null || match === null || selected.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const capabilityId = match.capability!.id;
      const opened = await openConsultThread(sessionId, capabilityId, selected);
      const result = await askConsult(sessionId, opened.thread.id, message, selected);
      setThread(result.thread);
      setTurns([result.turn]);
      setMatch(null);
      setMessage("");
      await loadAdvisors(capabilityId);
    } catch (failure) {
      fail(failure);
    } finally {
      setBusy(false);
    }
  }

  /** 후속 질문: 이미 열린 스레드 안에서 대상과 조건이 다시 정해진다. */
  async function followUp(): Promise<void> {
    if (busy || thread === null || message.trim() === "" || selected.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const result = await askConsult(sessionId, thread.id, message, selected);
      setThread(result.thread);
      setTurns((previous) => [...previous, result.turn]);
      setMessage("");
      // 등록이 늦게 이뤄졌더라도 다음 턴에는 후보로 보여야 한다
      await loadAdvisors(thread.capability_id);
    } catch (failure) {
      fail(failure);
    } finally {
      setBusy(false);
    }
  }

  function restart(): void {
    setMatch(null);
    setThread(null);
    setTurns([]);
    setAdvisors([]);
    setSelected([]);
    setError(null);
  }

  const inThread = thread !== null;
  const composerHint = inThread
    ? selected.length === 0
      ? "오른쪽에서 물어볼 AI 를 한 곳 이상 고르세요"
      : `조건을 바꾸거나 회사를 빼고 다시 물어볼 수 있습니다`
    : "어느 AI 에 물을지는 보내면 Baton 이 골라 줍니다";

  return (
    <main className="mx-auto max-w-6xl px-6 py-8">
      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(260px,1fr)]">
        <div className="space-y-4">
          <header className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h1 className="text-lg font-medium text-neutral-900">금융 AI 협업 Workspace</h1>
              <p className="mt-1 text-sm leading-relaxed text-neutral-600">
                하고 싶은 일을 그대로 쓰면, Baton 이 그 목적에 필요한 능력을 가진 금융사 AI 를
                찾아 각자 처리할 수 있는 요청으로 나눠 보내고 돌아온 답만 모아 정리합니다.
              </p>
            </div>
            {inThread && (
              <button
                type="button"
                onClick={restart}
                className="shrink-0 rounded-lg border border-neutral-300 px-3 py-2 text-xs text-neutral-700 hover:border-neutral-400"
              >
                새 목적으로 시작
              </button>
            )}
          </header>

          {!inThread && match === null && (
            <div className="rounded-lg border border-neutral-200 bg-white p-6">
              <h2 className="text-sm font-medium text-neutral-900">무엇을 찾고 계신가요?</h2>
              <p className="mt-1 text-xs leading-relaxed text-neutral-600">
                금융사를 먼저 고르지 않아도 됩니다. 목적을 쓰면 그 일을 할 수 있는 AI 를 찾아
                보여드리고, 물어볼 곳은 그때 정하시면 됩니다.
              </p>
              <ul className="mt-3 space-y-2">
                {EXAMPLES.map((example) => (
                  <li key={example}>
                    <button
                      type="button"
                      onClick={() => setMessage(example)}
                      className="w-full rounded-md border border-neutral-200 px-3 py-2 text-left text-sm text-neutral-700 hover:border-neutral-400"
                    >
                      {example}
                    </button>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-xs text-neutral-500">
                예시는 입력창을 채울 뿐입니다. 저장된 답이 나오지 않고, 직접 쓴 문장과 똑같이
                처리됩니다.
              </p>
            </div>
          )}

          {match !== null && (
            <MatchPanel
              match={match}
              selected={selected}
              onChange={setSelected}
              onConfirm={() => void startThread()}
              onCancel={() => setMatch(null)}
              busy={busy}
            />
          )}

          {turns.length > 0 && (
            <div className="space-y-6">
              {turns.map((turn) => (
                <ConsultTurnView key={turn.id} turn={turn} />
              ))}
            </div>
          )}

          {busy && (
            <p className="flex items-center gap-2 text-sm text-neutral-600">
              <Spinner />
              {match === null && !inThread
                ? "이 목적을 맡을 수 있는 AI 를 찾고 있습니다…"
                : "고른 금융사 AI 에 동시에 묻고 있습니다…"}
            </p>
          )}
          {error !== null && (
            <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
              {error}
            </p>
          )}
          <div ref={streamEnd} />

          {match === null && (
            <form
              className="sticky bottom-4 rounded-lg border border-neutral-300 bg-white p-3"
              onSubmit={(event) => {
                event.preventDefault();
                void (inThread ? followUp() : requestMatch());
              }}
            >
              <label htmlFor="consult-message" className="sr-only">
                금융 목적
              </label>
              <textarea
                id="consult-message"
                rows={2}
                value={message}
                disabled={busy}
                onChange={(event) => setMessage(event.target.value)}
                placeholder={
                  inThread
                    ? "예: 연회비 조건은 없애고 마일리지 중심으로 다시 찾아줘"
                    : "예: 해외여행에 좋은 카드를 찾고 싶어요. 연회비는 3만원 이하로요."
                }
                className="w-full resize-none text-sm text-neutral-900 outline-none placeholder:text-neutral-400"
              />
              <div className="mt-2 flex items-center justify-between gap-3">
                <span className="text-xs text-neutral-500">{composerHint}</span>
                <button
                  type="submit"
                  disabled={busy || message.trim() === "" || (inThread && selected.length === 0)}
                  className="rounded-lg bg-neutral-900 px-4 py-2 text-sm font-medium text-white disabled:bg-neutral-300"
                >
                  {inThread ? "보내기" : "AI 찾기"}
                </button>
              </div>
            </form>
          )}
        </div>

        <aside className="space-y-6">
          {inThread && (
            <AdvisorPicker
              advisors={advisors}
              selected={selected}
              onChange={setSelected}
              disabled={busy}
            />
          )}
          <section aria-label="데이터 경계" className="rounded-lg border border-neutral-200 bg-white p-4">
            <h2 className="text-sm font-medium text-neutral-900">각 AI 가 보는 범위</h2>
            <ul className="mt-2 space-y-1.5 text-xs leading-relaxed text-neutral-600">
              <li>· 각 금융사 AI 는 자기 회사 상품 데이터만 읽습니다.</li>
              <li>· 다른 회사의 상품이나 답변은 서로 볼 수 없습니다.</li>
              <li>· 한 회사도 영역마다 다른 AI 를 운영하고, 담당이 아닌 AI 에는 묻지 않습니다.</li>
              <li>· 회사가 받겠다고 선언하지 않은 조건은 전달되지 않습니다.</li>
              <li>· 마이데이터로 받은 계좌·거래는 상담 요청에 포함되지 않습니다.</li>
            </ul>
            <p className="mt-3 text-xs text-neutral-500">
              무엇이 나가고 무엇이 막혔는지는 각 응답 카드 위에 그대로 적힙니다.
            </p>
          </section>
          <Link
            href="/corp"
            className="block rounded-lg border border-neutral-300 px-4 py-3 text-center text-sm text-neutral-700 hover:border-neutral-400"
          >
            기관 콘솔에서 우리 AI 등록하기
          </Link>
        </aside>
      </div>
    </main>
  );
}
