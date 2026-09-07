import { describe, expect, it } from "vitest";

import requestsFixture from "@/fixtures/requests.json";
import type { CompanyRequest } from "@/types/api";

import { isFiling, needsAcknowledgement, requestStatusLabel } from "./corp-requests";

// step 0 이 서버에서 캡처한 실제 요청함 응답이다 — 접수 요청의 result_type 은 null 이 아니라 "filing" 이다
const [filed] = requestsFixture.items as unknown as CompanyRequest[];

describe("기업 요청함의 접수 확인 대상", () => {
  it("서버가 접수로 분류한 요청은 접수 확인을 기다린다", () => {
    expect(isFiling(filed)).toBe(true);
    expect(needsAcknowledgement(filed)).toBe(true);
  });

  it("종착 결과가 붙은 요청과 이미 확인된 요청은 확인할 것이 없다", () => {
    expect(needsAcknowledgement({ ...filed, result_type: "draft_received" })).toBe(false);
    expect(needsAcknowledgement({ ...filed, result_type: "registration" })).toBe(false);
    expect(needsAcknowledgement({ ...filed, status: "confirmed", status_label: "확인됨" })).toBe(false);
  });
});

describe("requestStatusLabel", () => {
  const base = filed;

  it("접수형 요청은 서버가 준 라벨을 그대로 쓴다", () => {
    expect(requestStatusLabel(base)).toBe(base.status_label);
  });

  // 상담은 접수번호로 끝나지 않는다 — 같은 filed 를 기관 화면에서 "답변함"으로 읽는다
  it("상담 요청은 답변으로 끝난 것으로 읽는다", () => {
    expect(
      requestStatusLabel({ ...base, result_type: "advice", status: "filed", status_label: "접수됨" }),
    ).toBe("답변함");
  });
});
