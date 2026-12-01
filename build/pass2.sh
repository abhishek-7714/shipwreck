#!/bin/bash
# Usage: build/pass2.sh <provider: anthropic|meta|gemini> <agent-spec>
# Runs the three second-pass variants (control, reflection, feedback) for one model in parallel, with live output.
cd "$(dirname "$0")/.."
set -a; . ~/.config/tradewinds/$1.env; set +a
case "$1" in
  meta)   export OPENAI_API_KEY="$META_API_KEY" OPENAI_BASE_URL=https://api.meta.ai/v1 ;;
  gemini) export OPENAI_API_KEY="$GEMINI_API_KEY" OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/ ;;
  *)      unset OPENAI_BASE_URL ;;
esac
echo "=== $2: second pass on seed 3001 (control | reflection | feedback) — $(date +%H:%M)"
for v in control reflection feedback; do
  uv run python -u -m tradewinds.learning --agent "$2" --effort medium --variant $v 2>&1 | grep --line-buffered -v "^\s\|^Traceback\|File \"" &
done
wait
uv run python -m tradewinds.learning --report
echo "=== $2: ALL DONE $(date +%H:%M)"
