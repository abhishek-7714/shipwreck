#!/bin/bash
# Usage: run-role.sh <model-id> <prompt-file>
# Starts an interactive Claude Code session with the given model, seeded with the role prompt.
set -e
MODEL="$1"
PROMPT_FILE="$2"
cd "$(dirname "$0")"
exec claude --model "$MODEL" --permission-mode acceptEdits "$(cat "$PROMPT_FILE")"
