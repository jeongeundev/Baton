import type { ConsultConstraints } from "@/types/api";

// 조건 이름은 상담 영역마다 다르다 (server/orchestrator/capabilities.py 의 fields_vocab).
// 서버가 쓰는 경로 그대로는 "무엇이 나갔는지"가 읽히지 않으므로 여기서 화면 말로 옮긴다.
const CONSTRAINT_LABELS: Record<string, string> = {
  annual_fee_max_krw: "연회비 상한",
  benefit_focus: "원하는 혜택",
  card_type: "카드 종류",
  amount_krw: "금액",
  loan_purpose: "자금 용도",
  repayment_years: "상환 기간",
  term_months: "가입 기간",
  product_type: "상품 종류",
};

const CONSTRAINT_PREFIX = "constraints.";

export function fieldLabel(path: string): string {
  if (path === "goal") return "목적";
  const key = path.startsWith(CONSTRAINT_PREFIX) ? path.slice(CONSTRAINT_PREFIX.length) : path;
  return CONSTRAINT_LABELS[key] ?? path;
}

export function fieldLabels(paths: string[]): string {
  return paths.map(fieldLabel).join(", ");
}

function formatValue(key: string, value: string | number): string {
  if (typeof value === "number") {
    if (key === "repayment_years") return `${value}년 이내`;
    if (key === "term_months") return `${value}개월`;
    return `${value.toLocaleString("ko-KR")}원 이하`;
  }
  if (key === "card_type") return value === "check" ? "체크카드" : "신용카드";
  return value;
}

/** 조건을 사람이 읽는 한 줄로. 없는 조건은 아예 걸리지 않았다는 뜻이다. */
export function constraintSummary(constraints: ConsultConstraints): string[] {
  return Object.entries(constraints).map(
    ([key, value]) => `${CONSTRAINT_LABELS[key] ?? key} ${formatValue(key, value)}`,
  );
}
