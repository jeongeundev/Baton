"use client";

import type { ReactElement } from "react";

import { readString, readStrings } from "@/lib/detail";
import { agentName } from "@/lib/event-labels";
import type { AuditEvent } from "@/types/api";

// Work 제목은 서버가 "기관명 — 업무명" 으로 만든다. 화면이 능력 id 를 한국어로 다시 지으면
// 기관이 실제로 무엇을 요청받았는지와 갈라지므로, 서버가 준 문자열에서 잘라 쓴다.
const TITLE_SEPARATOR = " — ";

type Turn =
  | { kind: "request"; key: string; agentId: string; task: string; reason: string | null; blocked: string[] }
  | { kind: "reply"; key: string; agentId: string; receipt: string | null }
  | { kind: "relay"; key: string; from: string | null; to: string | null; carried: string[] }
  | { kind: "input"; key: string; agentId: string; fields: string[] };

function taskName(title: string | null): string {
  if (title === null) return "업무";
  const index = title.indexOf(TITLE_SEPARATOR);
  return index === -1 ? title : title.slice(index + TITLE_SEPARATOR.length);
}

// 중계와 차단은 work_id 없이 step_id 만 들고 온다 (audit.py). 어느 기관 이야기인지는
// 그 step 을 맡은 위임에서만 알 수 있으므로 전체를 한 번 훑어 색인을 먼저 만든다.
function index(events: AuditEvent[]) {
  const titleOf = new Map<string, string>();
  const agentOfStep = new Map<string, string>();
  const blockedOfStep = new Map<string, string[]>();

  for (const event of events) {
    if (event.type === "work_created" && event.work_id !== null) {
      const title = readString(event.detail, "title");
      if (title !== null) titleOf.set(event.work_id, title);
    }
    const stepId = readString(event.detail, "step_id");
    const agentId = readString(event.detail, "agent_id");
    if (event.type === "delegation_started" && stepId !== null && agentId !== null) {
      agentOfStep.set(stepId, agentId);
    }
    if (event.type === "field_blocked" && stepId !== null) {
      const blocked = blockedOfStep.get(stepId) ?? [];
      blockedOfStep.set(stepId, [...blocked, ...readStrings(event.detail, "blocked_fields")]);
    }
  }
  return { titleOf, agentOfStep, blockedOfStep };
}

function turnsOf(events: AuditEvent[]): Turn[] {
  const { titleOf, agentOfStep, blockedOfStep } = index(events);
  const turns: Turn[] = [];

  for (const event of events) {
    const key = String(event.id);
    const agentId = readString(event.detail, "agent_id");
    const stepId = readString(event.detail, "step_id");

    if (event.type === "delegation_started" && agentId !== null) {
      turns.push({
        kind: "request",
        key,
        agentId,
        task: taskName(event.work_id === null ? null : titleOf.get(event.work_id) ?? null),
        reason: readString(event.detail, "reason"),
        blocked: stepId === null ? [] : blockedOfStep.get(stepId) ?? [],
      });
    }
    if (event.type === "delegation_succeeded" && agentId !== null) {
      turns.push({ kind: "reply", key, agentId, receipt: readString(event.detail, "receipt_number") });
    }
    if (event.type === "relay_started") {
      turns.push({
        kind: "relay",
        key,
        from: agentOfStep.get(readString(event.detail, "from_step") ?? "") ?? null,
        to: agentOfStep.get(readString(event.detail, "to_step") ?? "") ?? null,
        carried: readStrings(event.detail, "carried"),
      });
    }
    if (event.type === "input_requested" && agentId !== null) {
      turns.push({ kind: "input", key, agentId, fields: readStrings(event.detail, "fields") });
    }
  }
  return turns;
}

function Speaker({ from, to }: { from: string; to: string }): ReactElement {
  return (
    <p className="text-xs text-neutral-500">
      <span className="text-neutral-300">{from}</span>
      <span aria-hidden="true"> → </span>
      <span className="text-neutral-300">{to}</span>
    </p>
  );
}

function TurnItem({ turn }: { turn: Turn }): ReactElement {
  if (turn.kind === "request") {
    return (
      <li className="border-l-2 border-neutral-700 pl-4">
        <Speaker from="허브" to={agentName(turn.agentId)} />
        <p className="mt-1 text-sm text-neutral-200">{turn.task}을(를) 요청했습니다</p>
        {turn.reason !== null && (
          <p className="mt-1 text-xs leading-relaxed text-neutral-500">
            이 기관을 고른 이유 — {turn.reason}
          </p>
        )}
        {turn.blocked.length > 0 && (
          <p className="mt-1 text-xs text-amber-300">
            넘기지 않은 항목 {turn.blocked.length}개 — {turn.blocked.join(", ")}
          </p>
        )}
      </li>
    );
  }

  if (turn.kind === "reply") {
    return (
      <li className="border-l-2 border-emerald-800 pl-4">
        <Speaker from={agentName(turn.agentId)} to="허브" />
        <p className="mt-1 text-sm text-neutral-200">
          처리했습니다{turn.receipt === null ? "" : ` — 접수번호 ${turn.receipt}`}
        </p>
      </li>
    );
  }

  if (turn.kind === "input") {
    return (
      <li className="border-l-2 border-amber-800 pl-4">
        <Speaker from={agentName(turn.agentId)} to="사용자" />
        <p className="mt-1 text-sm text-neutral-200">
          {turn.fields.join(", ")}이(가) 추가로 필요하다고 알려왔습니다
        </p>
      </li>
    );
  }

  // 기관이 허브를 거치지 않고 다음 기관에게 직접 넘기는 지점이다 — 이 프로젝트의 주장이 화면에
  // 드러나는 유일한 자리라 다른 발화와 색을 다르게 둔다.
  return (
    <li aria-label="기관 간 전달" className="border-l-2 border-blue-600 pl-4">
      <Speaker from={turn.from === null ? "앞 기관" : agentName(turn.from)} to={turn.to === null ? "다음 기관" : agentName(turn.to)} />
      <p className="mt-1 text-sm text-blue-300">기관끼리 직접 넘겼습니다</p>
      <p className="mt-1 text-xs leading-relaxed text-neutral-400">
        넘긴 항목 {turn.carried.length}개 — {turn.carried.join(", ")}
      </p>
    </li>
  );
}

export default function AgentConversation({ events }: { events: AuditEvent[] }): ReactElement {
  const turns = turnsOf(events);

  return (
    <section className="rounded-lg border border-neutral-800 bg-[#141414] p-6" aria-label="에이전트 대화">
      <h2 className="text-sm font-medium text-neutral-400">에이전트끼리 주고받은 내용</h2>
      {turns.length === 0 ? (
        <p className="mt-4 text-sm text-neutral-500">아직 오간 요청이 없습니다.</p>
      ) : (
        <ol className="mt-4 space-y-4">
          {turns.map((turn) => <TurnItem key={turn.key} turn={turn} />)}
        </ol>
      )}
    </section>
  );
}
