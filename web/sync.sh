#!/bin/bash
# Refresh the web app's frozen copy of the benchmark engine and leaderboard data from the main repo.
# Run this deliberately when you want the deployed game to pick up engine or leaderboard changes;
# until then, nothing in the main repo can affect the web app.
set -e
cd "$(dirname "$0")"
SRC=../tradewinds
DST=server/shipwreck_engine
rm -rf "$DST"; mkdir -p "$DST"
for m in __init__ config rng worldgen economy weather actors events encounter observe engine baselines; do
  cp "$SRC/$m.py" "$DST/$m.py"
done
mkdir -p "$DST/agents" && : > "$DST/agents/__init__.py" && cp "$SRC/agents/base.py" "$DST/agents/base.py"  # baselines need Agent
cp ../results/leaderboard.json data/leaderboard.json
cp ../results/baselines-cache.json data/baselines-cache.json
{ echo "synced_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "source_commit=$(git -C .. rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "engine_version=$(grep -o 'ENGINE_VERSION = "[^"]*"' $DST/engine.py | cut -d'"' -f2)"; } > "$DST/SYNCED"
echo "Synced engine + data:"; cat "$DST/SYNCED"
