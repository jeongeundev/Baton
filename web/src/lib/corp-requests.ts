import type { CompanyRequest } from "@/types/api";

// result_type 은 server/orchestrator/capabilities.py 의 capability 규격에서 온다.
// 접수(filing)만 기관이 [접수 확인]으로 닫고, 초안 수령·등록 완료는 그 자체가 종착 결과다.
const FILING = "filing";

export function isFiling(request: CompanyRequest): boolean {
  return request.result_type === FILING;
}

export function needsAcknowledgement(request: CompanyRequest): boolean {
  return isFiling(request) && request.status !== "confirmed";
}
