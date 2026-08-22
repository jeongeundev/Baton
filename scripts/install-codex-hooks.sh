#!/bin/bash
# codex 훅 설치기 — scripts/hooks/codex-*.sh 를 전역 ~/.codex/hooks.json 에 등록한다.
#
# 왜 전역인가: codex 0.149 는 프로젝트 레이어의 훅 등록을 지원하지 않는다.
# .codex/hooks.json 도, .codex/config.toml 의 [hooks] 테이블도 무시된다
# (config.toml 의 다른 키는 정상 반영되므로 파싱 문제는 아니다 — 실측 확인).
# 그래서 등록만 전역에 두고, 실제 로직은 저장소 안의 스크립트에 남긴다.
#
# 등록되는 명령은 디스패처다: 현재 git 저장소 루트에 해당 스크립트가 있을 때만
# 실행하고 없으면 그냥 통과한다. 따라서 무관한 저장소에서는 아무 일도 하지 않고,
# 이 저장소의 어느 워크트리에서든 동작한다.
#
# 멱등하다. 재실행하면 기존 항목을 지우고 다시 넣는다.
# codex 를 업데이트하거나 Orca 가 hooks.json 을 덮어쓰면 다시 실행하라.

set -euo pipefail

HOOKS="${CODEX_HOME:-$HOME/.codex}/hooks.json"
command -v jq >/dev/null || { echo "ERROR: jq 가 필요합니다."; exit 1; }

[ -f "$HOOKS" ] || echo '{"hooks":{}}' > "$HOOKS"
BACKUP="$HOOKS.bak-$(date +%Y%m%d-%H%M%S)"
cp "$HOOKS" "$BACKUP"

# 저장소 루트를 매 호출마다 다시 구해서 해당 스크립트가 있을 때만 위임한다.
dispatch() {
  printf 'R=$(git rev-parse --show-toplevel 2>/dev/null) || exit 0; S="$R/scripts/hooks/%s"; [ -x "$S" ] || exit 0; exec bash "$S"' "$1"
}

jq \
  --arg block "$(dispatch codex-block-dangerous.sh)" \
  --arg tdd   "$(dispatch codex-tdd-guard.sh)" \
  --arg gate  "$(dispatch codex-verify-gate.sh)" \
  '
  # 이전에 설치한 항목 제거 — 명령에 우리 스크립트 경로가 들어간 그룹만 골라낸다.
  def strip: map(select(
    [.hooks[]?.command // ""] | map(test("scripts/hooks/codex-")) | any | not
  ));

  .hooks.PreToolUse = ((.hooks.PreToolUse // []) | strip) + [
    { matcher: "", hooks: [ { type: "command", command: $block, timeout: 10,
                              statusMessage: "위험 명령 검사" } ] },
    { matcher: "", hooks: [ { type: "command", command: $tdd, timeout: 15,
                              statusMessage: "TDD 가드 검사" } ] }
  ]
  | .hooks.Stop = ((.hooks.Stop // []) | strip) + [
    { matcher: "", hooks: [ { type: "command", command: $gate, timeout: 900,
                              statusMessage: "lint·test 게이트" } ] }
  ]
  ' "$BACKUP" > "$HOOKS"

echo "설치 완료: $HOOKS"
echo "백업:     $BACKUP"
echo
jq -r '.hooks | to_entries[] | "  \(.key): \(.value | length)개 그룹"' "$HOOKS"
echo
echo "대화형 codex 에서 한 번 /hooks 로 trust 하라 (codex exec 는 --dangerously-bypass-hook-trust 로 우회)."
