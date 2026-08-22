#!/bin/bash
# Codex Stop — 턴 종료 검증 게이트.
# 검증 자체는 기존 verify.sh 에 위임한다 (web=npm, server=pytest 이중 스택을
# 툴체인 존재 여부로 골라 실행하는 로직이 이미 거기 있다). 이 스크립트는
# verify.sh 의 exit 2 + stderr 규약을 codex 의 Stop 훅 JSON 으로 옮기기만 한다.
#
# codex 의 Stop block 은 턴을 거부하는 게 아니라 reason 을 새 프롬프트로 이어붙여
# 자가교정시킨다. .stop_hook_active 로 1회만 이어지게 막는다.

INPUT=$(cat)
ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
VERIFY="$ROOT/scripts/hooks/verify.sh"
ALLOW='{"continue": true}'

# 이미 Stop 훅으로 한 번 이어졌으면 더 반복하지 않는다.
ACTIVE=$(printf '%s' "$INPUT" | jq -r '.stop_hook_active // false')
[ "$ACTIVE" = "true" ] && { printf '%s\n' "$ALLOW"; exit 0; }

[ -f "$VERIFY" ] || { printf '%s\n' "$ALLOW"; exit 0; }

# verify.sh 는 자체적으로 stop_hook_active 를 보므로 false 를 넘겨 항상 검증시킨다.
FAILURE=$(printf '%s' '{"stop_hook_active": false}' | bash "$VERIFY" 2>&1 >/dev/null)

if [ -z "$FAILURE" ]; then
  printf '%s\n' "$ALLOW"
else
  jq -cn --arg r "검증이 실패했습니다. green이 될 때까지 고치세요.

$(printf '%s' "$FAILURE" | tail -n 40)" '{decision: "block", reason: $r}'
fi

exit 0
