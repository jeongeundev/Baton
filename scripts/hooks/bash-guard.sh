#!/bin/bash
# Bash Guard Hook — PreToolUse[Bash]
# 위험한 셸 명령을 차단한다.
# tool 입력은 환경변수가 아니라 stdin JSON 으로 전달된다.

INPUT=$(cat)
COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty')

# 명령이 없으면 통과
if [ -z "$COMMAND" ]; then
  exit 0
fi

# \s 는 BSD grep 에서 동작하지 않으므로 [[:space:]] 를 쓴다
DANGEROUS='rm[[:space:]]+-rf|git[[:space:]]+push[[:space:]]+--force|git[[:space:]]+reset[[:space:]]+--hard|DROP[[:space:]]+TABLE'

if echo "$COMMAND" | grep -qE "$DANGEROUS"; then
  cat << EOF
{
  "hookSpecificOutput": {
    "hookEventName": "PreToolUse",
    "permissionDecision": "deny",
    "permissionDecisionReason": "BLOCKED: 위험한 명령어가 감지되었습니다. (rm -rf / git push --force / git reset --hard / DROP TABLE)"
  }
}
EOF
fi

exit 0
