# Shipwreck - an AI evaluation benchmark

**Shipwreck** tests how well an AI model makes decisions when information keeps changing. It is a seeded,
turn-based merchant-captain game inspired by the *Pirates!* genre. Every model plays the same procedurally generated world,
and its score is how much wealth it builds in 150 in-game days without going broke or sinking.

The game engine is a small, dependency-free Python package called `tradewinds`. Model adapters cover Anthropic and any
OpenAI-compatible API (OpenAI, Gemini, Meta, OpenRouter, Ollama).

---

## Why this benchmark

Most model evaluations are static question answering. Shipwreck is built to test things a single prompt can't:

- **Decisions from stale information.** Remote prices are only known as old quotes with an `age_days` field. Every voyage
  is a bet on future prices made from old data.
- **A world that moves while you act.** Voyages take 2-6 days. Weather, prices, rival traders, pirate patrols and events
  change during the trip, and mid-voyage *interrupts* force re-planning.
- **Risk pricing with known odds.** Pirate encounters show `p_win`, `p_flee` and the toll. The model chooses fight, flee or
  pay, and a single roll resolves it.
- **Long-horizon trade-offs.** Wages drain cash every day, and a one-time ship upgrade has to pay for itself.
- **Fair comparison.** Every random element is seeded and independent of the player's actions (common random numbers),
  so on a given seed every model faces the same storms, events and market. Runs replay exactly from their log.

## How the game works

| Element | v1 |
|---|---|
| World | 10 procedurally generated ports on a graph, 3 sea zones, 5 goods |
| Horizon | 150 days, about 100-140 decisions per game |
| Random movers | Per-zone wind/storm chain with a noisy 2-day forecast; mean-reverting prices with seasonal drift; 2 rival merchants whose sales cause gluts; 3 pirate patrols; 4 event types (port closure, demand boom, supply glut, pirate surge) |
| Player | One ship, hull 0-100, cargo hold, daily wages, one hold upgrade |
| Actions (8) | `trade`, `sail`, `divert`, `continue`, `buy_info`, `repair`, `upgrade`, `wait`, `respond(fight/flee/pay)`, plus an optional `notes` memo |
| End | Day 150, sinking (hull 0), or bankruptcy (no gold, no cargo) |

**Clock.** Time is simulated and turn-based. The world is frozen while the model thinks, so API latency never affects the
score. The model is called only at decision points: arriving in port, a mid-voyage interrupt, or a pirate encounter.

**Observation.** Each call sends a fixed rules prompt (~2k tokens, cacheable) and a bounded JSON observation (≤1.5k tokens).
The observation includes the current day, gold, ship, cargo, stale price quotes with ages, weather forecasts, threats,
news, the interrupt reason, `legal_actions`, and the model's own notes (≤400 tokens). There is no conversation history: the
notes field is the model's only memory.

**Action.** The model calls one strict tool, `act`. An invalid action costs one in-game day and the error is returned in
the next observation. An unusable reply gets one retry, then a forced `wait`. Five consecutive failures end the run as a
`harness_failure`, which is reported separately and never counted as a game loss.

## Scoring

```
net worth = gold + cargo × 0.8 × reference price + 0.5 × upgrade cost (if upgraded)      # sinking: gold only
score S   = (NW_model − NW_random) / mean over seeds of (NW_greedy − NW_random)
```

- **0** = a random agent and **1** = a fixed, never-tuned greedy trader. Above 1 means the model beats greedy.
- Results are aggregated as the interquartile mean over seeds, with a paired bootstrap confidence interval. `score --compare`
  only claims "A > B" when it holds in ≥95% of seed resamples.
- Reported separately, never blended in: survival, max drawdown, invalid-action rate, parse failures and tokens per decision.

**Acceptance gates.** Five checks run on scripted baselines before any model run, to show the game measures skill:

| Gate | What it checks |
|---|---|
| G1 | A careful heuristic (age-discounted prices, storm avoidance, tolls) beats greedy, so information and risk handling pay |
| G2 | In ≥15% of decisions, the best action changes once you see the true current state, so information matters |
| G3 | Drops degenerate worlds where nobody can profit |
| G4 | No single trade route dominates |
| G5 | Idling loses money; sink rates are sensible (greedy 5-25%, careful <3%) |

The v1 settings passed all five gates on 80 fresh seeds that were not used for tuning (see `build/verify-log.md`).

## Results

<!-- leaderboard:start -->
Scores on seed 3000. Regenerated automatically after every run.

![Shipwreck leaderboard](results/leaderboard.svg)

| Rank | Player | Score S | Mean net worth | Seeds | Notes |
|---|---|---|---|---|---|
| 1 | **gpt-6.2-sol** | 1.25 | 47,899 | 1 | effort medium |
| 2 | **muse-wonder-1.0** | 1.03 | 39,399 | 1 | effort medium |
| - | *greedy (scripted)* | 1.00 | 38,200 | 1 | reference |
| 3 | **muse-spark-1.3** | 0.93 | 35,638 | 1 | effort medium |
| 4 | **claude-haiku-5-5** | 0.91 | 34,613 | 1 | effort medium |
| 5 | **claude-sonnet-5-5** | 0.87 | 33,329 | 1 | effort medium |
| - | *careful (scripted)* | 0.66 | 25,373 | 1 | reference |
| 6 | **gpt-5.4-mini** | 0.60 | 23,020 | 1 | effort medium |
| 7 | **gemini-3.5-flash-lite** | 0.00 | 143 | 1 | effort medium, bankrupt day 27.5 |
| - | *random (mean of 10)* | 0.00 | 31 | 1 | reference |
<!-- leaderboard:end -->

> **Read this as a smoke test, not a leaderboard.** It is one seed. The measured per-seed spread of paired score
> differences is about 0.78, so a reliable ranking needs about 80 seeds, and even then only gaps of about ΔS ≥ 0.25
> can be resolved. On this particular seed, careful play also scores below greedy.

What happened:
- **gpt-6.2-sol** beat the greedy reference by 25% in about 8 minutes of play.
- **muse-wonder-1.0** (1.03) narrowly beat greedy, and **muse-spark-1.3** (0.93) came close. Both finished all 150 days
  without sinking or making an invalid move.
- **claude-haiku-5-5** (0.91) and **claude-sonnet-5-5** (0.87) both finished all 150 days without sinking. Their 0.04 gap is
  far below what one seed can resolve, so on this evidence they are tied.
- **gpt-5.4-mini** used 279k output tokens over 126 calls and still finished below greedy.
- **gemini-3.5-flash-lite** made a good first trade, then spent almost all its cash on the ship upgrade, which also raised
  its daily wage. After that it sailed back and forth between two ports with an empty hold until wages bankrupted it.

All logs are in `runs/smoke/` and replay exactly with `python -m tradewinds.runner --replay <log>`.

## Quick start

Requires Python ≥3.10 and [uv](https://github.com/astral-sh/uv).

```bash
uv venv --python 3.12 && uv pip install -e ".[openai]"

# Play the scripted baselines and run the acceptance gates (free, local)
uv run python -m tradewinds.gates --seeds 1000-1079 --workers 8

# Test the harness without any API calls
uv run python -m tradewinds.runner --agent anthropic:claude-opus-5-5 --effort medium --seeds 3000-3000 --dry-run --out runs/dry

# Live runs (--effort is required, so models are compared at an explicit setting)
export ANTHROPIC_API_KEY=...   # Anthropic
uv run python -m tradewinds.runner --agent anthropic:claude-opus-5-5 --effort medium --seeds 3000-3000 --out runs/smoke

export OPENAI_API_KEY=...      # OpenAI (uses the Responses API automatically)
uv run python -m tradewinds.runner --agent openai:gpt-6.2-sol --effort medium --seeds 3000-3000 --out runs/smoke

# Any OpenAI-compatible endpoint, e.g. Gemini
export OPENAI_API_KEY=$GEMINI_API_KEY OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
uv run python -m tradewinds.runner --agent openai:gemini-3.5-flash-lite --effort medium --seeds 3000-3000 --out runs/smoke

# Every live run regenerates results/leaderboard.svg and the README table automatically.
# To rebuild them by hand from a directory of logs:
uv run python -m tradewinds.report --runs runs/smoke

# Meta Model API (Muse models)
export OPENAI_API_KEY=$META_API_KEY OPENAI_BASE_URL=https://api.meta.ai/v1
uv run python -m tradewinds.runner --agent openai:muse-spark-1.3 --effort medium --seeds 3000-3000 --out runs/smoke

# Replay a log and score a set of runs
uv run python -m tradewinds.runner --replay runs/smoke/openai_gpt-6.2-sol/3000.jsonl
uv run python -m tradewinds.score --runs runs/ --gates runs/gates-test.json
```

Run the tests with `uv run python -m unittest discover -s tests -v`. They cover determinism (including across processes with
different hash seeds), common random numbers, replay, and a 200-seed fuzz test with the loss-cap invariants.

**Ollama.** Local models need a context window of at least ~8k tokens. Ollama's default of 4,096 silently truncates the
prompt.

### Seed ranges

| Range | Use |
|---|---|
| 0-119 | Used for tuning and verification. Do not use them for scoring. |
| 1000-1079 | Pre-registered acceptance gate run |
| 2000-2079 | Test set (80 seeds), screened by G3 in `runs/gates-test.json` |
| 3000-3009 | Public dev seeds |

Because this repository is public, the test range is public too. For a held-out leaderboard, pick a fresh seed range,
run `tradewinds.gates` on it once to produce `kept_seeds`, and keep the range private.

## Repository layout

```
tradewinds/          game engine, baselines, runner, scoring, gates
  agents/            Anthropic and OpenAI-compatible adapters, fake clients for --dry-run
  rules.md           the rules prompt every model receives
tests/               determinism, CRN, replay and fuzz tests
runs/smoke/          logs of the model runs above
results/             leaderboard.svg + leaderboard.json (auto-generated) and a baseline-score cache
discussion/          design debate (3 rounds) and decision.md, the spec
build/               build plan, interface contract and verification log
prompts/, launch.sh  the multi-agent setup that designed and built this (one Opus leader, three Sonnet agents)
```

## How it was built

Shipwreck was designed and built by a team of AI agents: an Opus leader and three Sonnet agents (game design, benchmark
methodology, feasibility and verification). They debated the design over three rounds (`discussion/`), then built it in
parallel against a frozen interface contract, with one agent acting as an independent verifier (`build/`). Balance was tuned
by changing numbers only, never by adding mechanics, and the baselines and settings were frozen before the final acceptance run.

## Known limitations

- **Resolution.** At 80 seeds, only score gaps of about ΔS ≥ 0.25 are reliable. Trajectories diverge early and compound,
  so seed variance is high.
- **Most of the careful heuristic's edge comes from avoiding sinking.** On seeds where greedy did not sink, the information-handling edge
  is small (+0.13). Strengthening the value of information is the main v1.1 goal.
- **G1 and G4 pass narrowly.** G1's margin was 0.156 against a 0.15 threshold; G4's median top-route share is 33-38%
  against a 40% threshold.
- Greedy grows to 11-19× its starting wealth. Capping compounding (not trade margins) is planned for v1.1.
