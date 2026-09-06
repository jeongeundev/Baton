// UI_GUIDE 「애니메이션」— 진행 중 표시는 정적 뱃지 + 스피너 1종. 스피너는 이 하나만 쓴다
export default function Spinner() {
  return <span aria-hidden="true" className="size-4 animate-spin rounded-full border-2 border-neutral-300 border-t-blue-500" />;
}
