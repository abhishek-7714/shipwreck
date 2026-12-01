#!/bin/bash
# Live first-pass run of claude-opus-5-5 on the leaderboard map (seed 3000).
cd "$(dirname "$0")/.."
set -a; . ~/.config/tradewinds/anthropic.env; set +a; unset OPENAI_BASE_URL
echo "=== claude-opus-5-5 on seed 3000 (medium effort) — $(date +%H:%M)"
uv run python -u -m tradewinds.runner --agent anthropic:claude-opus-5-5 --effort medium --seeds 3000-3000 --out runs/smoke --live 2>&1 | grep --line-buffered -v "^\s"
echo "=== done $(date +%H:%M)"
