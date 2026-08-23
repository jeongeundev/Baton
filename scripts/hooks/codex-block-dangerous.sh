#!/bin/bash
# Codex PreToolUse — 위험 명령 차단.
# .codex/hooks.json 은 matcher 를 생략해 모든 툴에 이 훅을 건다. 이유: codex 의 셸 툴
# 이름은 버전·기능 플래그에 따라 shell / shell_command / unified_exec 로 갈리고,
# Claude Code 의 "Bash" 는 어느 것과도 매치되지 않는다. 그래서 이름으로 거르지 않고
# 명령 문자열이 실제로 있을 때만 검사한다.
#
# 입력: stdin JSON. 명령은 툴에 따라 .tool_input.command (문자열 또는 argv 배열)
# 또는 .tool_input.cmd 에 담긴다.

INPUT=$(cat)

CMD=$(printf '%s' "$INPUT" | jq -r '
  (.tool_input.command // .tool_input.cmd // "") as $c
  | if ($c | type) == "array" then ($c | join(" ")) else ($c | tostring) end')

# 명령이 없는 툴(apply_patch 등)이면 통과
if [ -z "$CMD" ]; then
  exit 0
fi

# \s 는 BSD grep 에서 동작하지 않으므로 [[:space:]] 를 쓴다
DANGEROUS='rm[[:space:]]+-rf|git[[:space:]]+push[[:space:]]+--force|git[[:space:]]+reset[[:space:]]+--hard|DROP[[:space:]]+TABLE'

if printf '%s' "$CMD" | grep -qE "$DANGEROUS"; then
  jq -cn '{
    hookSpecificOutput: {
      hookEventName: "PreToolUse",
      permissionDecision: "deny",
      permissionDecisionReason: "BLOCKED: 위험한 명령어가 감지되었습니다. (rm -rf / git push --force / git reset --hard / DROP TABLE)"
    }
  }'
fi

exit 0
