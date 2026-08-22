#!/bin/bash
# Codex PreToolUse — TDD 가드.
# codex 의 편집 툴은 apply_patch 이고 입력이 .tool_input.file_path 가 아니라
# 패치 텍스트다. 거기서 대상 파일을 뽑아 기존 file_path 기반 tdd-guard.sh 에 위임해
# "어떤 파일이 테스트를 요구하는가" 판정 규칙을 한 벌만 유지한다.
#
# matcher 를 생략해 모든 툴에 걸리므로, 대상 파일을 못 찾으면 조용히 통과한다.

INPUT=$(cat)
ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
GUARD="$ROOT/scripts/hooks/tdd-guard.sh"
[ -f "$GUARD" ] || exit 0

# 1) file_path 를 직접 주는 툴이면 그대로 쓴다.
FILES=$(printf '%s' "$INPUT" | jq -r '.tool_input.file_path // empty')

# 2) apply_patch 면 패치 텍스트에서 Add/Update/Delete File 경로를 추출한다.
#    freeform 호출은 .tool_input.input, 셸 경유 호출은 .tool_input.command 에 담긴다.
if [ -z "$FILES" ]; then
  PATCH=$(printf '%s' "$INPUT" | jq -r '
    (.tool_input.input // .tool_input.patch // .tool_input.command // "") as $c
    | if ($c | type) == "array" then ($c | join("\n")) else ($c | tostring) end')
  FILES=$(printf '%s\n' "$PATCH" | sed -nE 's/^\*\*\* (Add|Update|Delete) File: (.+)$/\2/p')
fi

[ -z "$FILES" ] && exit 0

# 각 대상 파일을 기존 가드에 위임 — 하나라도 deny 면 그 결과를 그대로 반환한다.
while IFS= read -r f; do
  [ -z "$f" ] && continue
  payload=$(jq -cn --arg p "$f" '{tool_input: {file_path: $p}}')
  out=$(printf '%s' "$payload" | bash "$GUARD")
  if printf '%s' "$out" | grep -q '"permissionDecision": *"deny"'; then
    printf '%s\n' "$out"
    exit 0
  fi
done <<< "$FILES"

exit 0
