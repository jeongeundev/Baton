import type { CompanyRequest } from "@/types/api";

// result_type 은 server/orchestrator/capabilities.py 의 capability 규격에서 온다.
// 접수(filing)만 기관이 [접수 확인]으로 닫고, 초안 수령·등록 완료는 그 자체가 종착 결과다.
const FILING = "filing";
const ADVICE = "advice";

export function isFiling(request: CompanyRequest): boolean {
  return request.result_type === FILING;
}

export function needsAcknowledgement(request: CompanyRequest): boolean {
  return isFiling(request) && request.status !== "confirmed";
}

/** 상담은 접수가 아니라 답변으로 끝난다 — 같은 "filed" 를 기관 화면에서 그렇게 읽는다. */
export function requestStatusLabel(request: CompanyRequest): string {
  return request.result_type === ADVICE && request.status === "filed"
    ? "답변함"
    : request.status_label;
}
