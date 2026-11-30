#!/bin/bash
# Launches the four-pane benchmark team in one cmux workspace.
#   Left:  Opus leader (claude-opus-5-5)
#   Right: three Sonnet researchers (claude-sonnet-5-5), stacked
set -e

EVAL="$(cd "$(dirname "$0")" && pwd)"
RUN="$EVAL/run-role.sh"
OPUS=claude-opus-5-5
SONNET=claude-sonnet-5-5

layout=$(cat <<JSON
{"direction":"horizontal","split":0.4,"children":[
  {"pane":{"surfaces":[{"type":"terminal","command":"$RUN $OPUS $EVAL/prompts/leader.md"}]}},
  {"direction":"vertical","split":0.33,"children":[
    {"pane":{"surfaces":[{"type":"terminal","command":"$RUN $SONNET $EVAL/prompts/researcher-1.md"}]}},
    {"direction":"vertical","split":0.5,"children":[
      {"pane":{"surfaces":[{"type":"terminal","command":"$RUN $SONNET $EVAL/prompts/researcher-2.md"}]}},
      {"pane":{"surfaces":[{"type":"terminal","command":"$RUN $SONNET $EVAL/prompts/researcher-3.md"}]}}
    ]}
  ]}
]}
JSON
)

echo "$layout" | python3 -m json.tool > /dev/null && echo "layout JSON valid"
cmux new-workspace --name "eval-benchmark" --cwd "$EVAL" --focus true --layout "$layout"
echo "Launched eval-benchmark: leader=$OPUS, researchers=$SONNET x3"
