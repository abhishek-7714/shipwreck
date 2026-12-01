<p align="center">
  <img src="assets/banner.svg" alt="Shipwreck - an AI evaluation benchmark" width="100%">
</p>

<p align="center">
  <b>Can an AI run a merchant ship for 150 days on stale prices, through storms and pirates, without going broke?</b>
</p>

<p align="center">
  <img alt="models tested" src="https://img.shields.io/badge/models_tested-8-1f6feb?style=for-the-badge">
  <img alt="providers" src="https://img.shields.io/badge/OpenAI_·_Anthropic_·_Google_·_Meta-555?style=for-the-badge">
  <img alt="deterministic" src="https://img.shields.io/badge/seeded_&_replayable-100%25-2ea043?style=for-the-badge">
  <img alt="python" src="https://img.shields.io/badge/python-3.10+-3776ab?style=for-the-badge&logo=python&logoColor=white">
</p>

<p align="center">
  <a href="#-leaderboard">Leaderboard</a> ·
  <a href="#-second-pass-can-it-learn-from-its-mistakes">Learning test</a> ·
  <a href="#️-play-it-yourself">Play it</a> ·
  <a href="#-the-game-in-60-seconds">The game</a> ·
  <a href="#-run-it-yourself">Run it</a> ·
  <a href="results/metrics.md">All metrics</a>
</p>

---

Most AI benchmarks ask a question and check the answer. **Shipwreck** drops a model into a living world and makes it
captain a trading ship. Prices go stale while it sails, storms roll in, rival merchants flood markets, pirates show up
with odds on the table, and wages drain the purse every single day. Every model plays the **exact same seeded world**,
and the game replays move for move from its log, so the comparison is fair.

## 🏆 Leaderboard

<!-- leaderboard:start -->
<p align="center"><img src="results/podium.svg" alt="Podium" width="760"></p>

### 📜 Captain's Log

- 🏆 **Top captain:** gpt-6.2-sol finished with a score of 1.25 (47,899 gold).
- 💸 **Best value:** claude-haiku-5-5 scored 0.91 for $0.10 a game (8.9 points per dollar).
- 🧠 **Leanest thinker:** gpt-6.2-sol used 118 output tokens per decision. **Heaviest:** gpt-5.4-mini used 2,218.
- ⏱️ **Fastest full game:** claude-sonnet-5-5 (6.4 min). **Slowest:** gpt-5.4-mini (36.6 min).
- 💀 **Went under:** gemini-3.5-flash-lite went bankrupt on day 27.5 after it bought the ship upgrade on day 6 with almost all its gold and sailed 9 of 11 voyages with an empty hold.
- 😴 **Dropped anchor early:** claude-sonnet-5-5 stopped trading 13 days before the end and paid wages while idle.
- 🏴‍☠️ **Pirates:** 36 encounters across all captains; nobody chose to fight. Every captain paid the toll.
- 🎓 **Best learner:** gemini-3.5-flash-lite improved by +0.40 on a new map after writing its own lessons.

### 🏆 Full leaderboard

| | Captain | Score | Net worth | ⏱️ Time | 💵 Cost | Score per $ | 🧠 Output tokens | Outcome |
|:-:|---|:-:|--:|--:|--:|:-:|--:|---|
| 🥇 | **gpt-6.2-sol** | **1.25** | 47,899 | 7.8 min | $1.37 | 0.9 | 16,013 | ⚓ survived |
| 🥈 | **muse-wonder-1.0** | **1.03** | 39,399 | 14.4 min | $2.49 | 0.4 | 74,730 | ⚓ survived |
| 🤖 | *greedy (scripted)* | 1.00 | 38,200 | instant | $0 | - | - | reference |
| 🥉 | **claude-opus-5-5** | **0.98** | 37,562 | 9.2 min | $2.57 | 0.4 | 53,655 | ⚓ survived |
| 4 | **muse-spark-1.3** | **0.93** | 35,638 | 26.3 min | $1.49 | 0.6 | 205,565 | ⚓ survived |
| 5 | **claude-haiku-5-5** | **0.91** | 34,613 | 11.7 min | $0.10 | 8.9 | 119,465 | ⚓ survived |
| 6 | **claude-sonnet-5-5** | **0.87** | 33,329 | 6.4 min | $0.99 | 0.9 | 34,204 | ⚓ survived |
| 🤖 | *careful (scripted)* | 0.66 | 25,373 | instant | $0 | - | - | reference |
| 7 | **gpt-5.4-mini** | **0.60** | 23,020 | 36.6 min | $1.48 | 0.4 | 279,428 | ⚓ survived |
| 8 | **gemini-3.5-flash-lite** | **0.00** | 143 | 1.6 min | $0.03 | 0.1 | 1,143 | 💀 bankrupt day 27.5 |
| 🎲 | *random (mean of 10)* | 0.00 | 31 | instant | $0 | - | - | reference |

<sub>Seed 3000, `medium` effort for every model. Score 0 = random agent, 1 = a simple greedy script. Cost is estimated at list prices as of 2026-12-01. Every metric is defined in [results/metrics.md](results/metrics.md).</sub>

### 📈 The Race

<p align="center"><img src="results/race.svg" alt="Net worth over time" width="760"></p>

### ⚖️ Is it worth the wait, and the money?

<table><tr><td><img src="results/score-vs-time.svg" alt="Score vs time"></td><td><img src="results/score-vs-cost.svg" alt="Score vs cost"></td></tr></table>

<!-- leaderboard:end -->

> [!NOTE]
> These are smoke-test results on **one map**. Seed-to-seed variance is high: a reliable ranking needs about 80 seeds,
> and even then only score gaps of about 0.25 or more are meaningful. Read the order as a first look, not a verdict.

## 🔁 Second pass: can it learn from its mistakes?

Every captain gets a debrief of its first game, then sails a **brand-new map** (the same one for every model) three times:

| | Variant | What the model gets |
|:-:|---|---|
| ⚪ | **Control** | Nothing. Its baseline on the new map. |
| 🔵 | **Self-reflection** | A factual summary of its first game (net worth over time, idle days, empty voyages, losing sales, pirate choices), from which it writes its own lessons. |
| 🟠 | **Feedback** | A fixed critic (the same for every model) lists its mistakes. |

**Learning gain** = variant score minus control score. The lessons each model wrote or received are saved in
[`runs/pass2/`](runs/pass2).

<!-- learning:start -->
Pass 1 = each model's game on seed 3000. Pass 2 = seed 3001, a new map, played three ways. Gain = variant minus control. Regenerated automatically after every second-pass run.

![Shipwreck second pass](results/learning.svg)

| Model | Pass 1 S | Control | Self-reflection | Gain | Feedback | Gain | Time per game (C / R / F) |
|---|---|---|---|---|---|---|---|
| **muse-wonder-1.0** | 1.03 | 1.06 | 1.04 | -0.01 | 0.99 | -0.07 | 14 / 14 / 16 min |
| **claude-opus-5-5** | 0.98 | 0.86 | 1.05 | +0.20 | 0.92 | +0.07 | 8 / 10 / 9 min |
| **claude-sonnet-5-5** | 0.87 | 0.84 | 0.88 | +0.04 | 0.80 | -0.04 | 5 / 5 / 6 min |
| **muse-spark-1.3** | 0.93 | 0.81 | 0.91 | +0.11 | 0.37 | -0.43 | 23 / 24 / 25 min |
| **claude-haiku-5-5** | 0.91 | 0.55 | 0.86 | +0.32 | 0.53 | -0.02 | 10 / 11 / 9 min |
| **gemini-3.5-flash-lite** | 0.00 | 0.52 | 0.92 | +0.40 | 0.36 | -0.16 | 17 / 14 / 17 min |
<!-- learning:end -->

## 🕹️ Play it yourself

Think you can beat the AIs? The same engine runs as a small web app: click a port to sail, one-click **Buy max** /
**Sell everything**, keyboard shortcuts, and about 10 minutes per game. Every human game is replayed and verified on the
server, scored on the same scale, saved in the same log format as the models, and compared with them on the end screen.

The web game lives in its own folder, [`web/`](web), and deploys independently of the benchmark: it carries a frozen copy of
the engine and a leaderboard snapshot, refreshed only when you run `web/sync.sh`.

```bash
cd web && pip install -r requirements.txt && uvicorn server.app:app      # http://localhost:8000
# or: docker build -t shipwreck-web web/ && docker run -p 8000:8000 -v shipwreck-data:/data shipwreck-web
```

<sub>The browser shows the same observation the models get, plus arithmetic helpers (best known buyer, margin, what your cargo
would sell for at each reachable port, computed only from quotes you already have). Human games are stored in
`SHIPWRECK_DATA` (default `web/runs/`).</sub>

## 🎮 The game in 60 seconds

```mermaid
flowchart LR
    A["🧭 Observe<br/>gold, cargo, hull,<br/>stale price quotes,<br/>forecast, news"] --> B["🤔 Think<br/>(the model)"]
    B --> C["⚡ Act<br/>trade · sail · divert<br/>repair · upgrade · wait<br/>fight / flee / pay"]
    C --> D["🌊 World moves<br/>2-6 days at sea:<br/>prices drift, storms,<br/>rivals, pirates"]
    D -->|"interrupt or arrival"| A
```

| | |
|---|---|
| 🗺️ **World** | 10 procedurally generated ports, 3 sea zones, 5 goods, a fresh map for every seed |
| 📅 **Horizon** | 150 days, about 100-140 decisions per game |
| 📉 **Stale information** | Remote prices are old quotes with an age. Every voyage is a bet on future prices. |
| ⛈️ **Moving world** | Per-zone storms with noisy forecasts, mean-reverting prices, rival gluts, 4 event types |
| 🏴‍☠️ **Risk with known odds** | Pirates show `p_win`, `p_flee` and the toll; the model picks fight, flee or pay |
| 💸 **Pressure** | Daily wages, a one-time ship upgrade, and bankruptcy or sinking ends the game early |
| 🧠 **Memory** | No chat history. The model's only memory is a 400-token notes field it rewrites each turn. |

**How it's scored:** 0 = a random agent, 1 = a simple greedy trading script. Above 1 means the model out-traded the script.

<details>
<summary><b>📏 Scoring, fairness and the acceptance gates</b></summary>

<br>

```
net worth = gold + cargo × 0.8 × reference price + 0.5 × upgrade cost (if upgraded)      # sinking: gold only
score S   = (NW_model − NW_random) / mean over seeds of (NW_greedy − NW_random)
```

- **Fair:** every random element is seeded and independent of the player's actions (common random numbers), so every
  model meets the same storms, events and market on the same days.
- **Replayable:** any game replays move for move from its log (`python -m tradewinds.runner --replay <log>`).
- **No latency penalty in the score:** the world is frozen while the model thinks; time and cost are reported separately.
- **Failures are separated:** invalid actions cost a day; broken API replies are retried, and repeated failures end the
  run as a `harness_failure`, which is never counted as a game loss.

Five gates ran on scripted baselines before any model run, to show the game measures skill. All passed on 80 fresh seeds:

| Gate | Checks |
|---|---|
| G1 | A careful heuristic beats greedy, so reading information and managing risk pays |
| G2 | In ≥15% of decisions, the best move changes once you see the true current state |
| G3 | Degenerate worlds (where nobody can profit) are screened out |
| G4 | No single trade route dominates |
| G5 | Idling loses money; sink rates are sensible |

Full design debate: [`discussion/`](discussion) · spec: [`discussion/decision.md`](discussion/decision.md) ·
verification log: [`build/verify-log.md`](build/verify-log.md).

</details>

## 🚀 Run it yourself

<details>
<summary><b>Quick start</b> (Python ≥3.10 and <a href="https://github.com/astral-sh/uv">uv</a>)</summary>

<br>

```bash
uv venv --python 3.12 && uv pip install -e ".[openai]"

# Free and local: scripted baselines + acceptance gates
uv run python -m tradewinds.gates --seeds 1000-1079 --workers 8

# Test the harness with a fake client (no API calls)
uv run python -m tradewinds.runner --agent anthropic:claude-opus-5-5 --effort medium --seeds 3000-3000 --dry-run --out runs/dry

# Live runs (--effort is required so models are compared at an explicit setting)
export ANTHROPIC_API_KEY=...
uv run python -m tradewinds.runner --agent anthropic:claude-sonnet-5-5 --effort medium --seeds 3000-3000 --out runs/smoke

export OPENAI_API_KEY=...                                   # OpenAI (Responses API used automatically)
uv run python -m tradewinds.runner --agent openai:gpt-6.2-sol --effort medium --seeds 3000-3000 --out runs/smoke

export OPENAI_API_KEY=$GEMINI_API_KEY OPENAI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
uv run python -m tradewinds.runner --agent openai:gemini-3.5-flash-lite --effort medium --seeds 3000-3000 --out runs/smoke

export OPENAI_API_KEY=$META_API_KEY OPENAI_BASE_URL=https://api.meta.ai/v1   # Meta Model API (Muse)
uv run python -m tradewinds.runner --agent openai:muse-spark-1.3 --effort medium --seeds 3000-3000 --out runs/smoke

# Second pass (learning test): control | reflection | feedback on a new map
uv run python -m tradewinds.learning --agent anthropic:claude-haiku-5-5 --variant reflection

# Rebuild every chart, table and results/metrics.md by hand
uv run python -m tradewinds.report --runs runs/smoke && uv run python -m tradewinds.learning --report
```

**Saved games:** every game is written move by move and resumes automatically if it stops (out of credits, crash, Ctrl-C): the logged moves are replayed on the engine with no model calls, checked against the log, and play continues. Use `--fresh` to start over.

Every live run regenerates the charts and the tables in this README automatically. Tests:
`uv run python -m unittest discover -s tests -v` (determinism across processes, common random numbers, replay, and a
200-seed fuzz test). **Ollama:** local models need a context window of at least ~8k tokens; the 4,096 default silently
truncates the prompt.

| Seeds | Use |
|---|---|
| 0-119 | Used for tuning and verification; don't score on them |
| 1000-1079 | Pre-registered acceptance gate run |
| 2000-2079 | 80-seed test set (public in this repo; for a held-out leaderboard, pick and screen a fresh private range) |
| 3000-3009 | Public dev seeds (the leaderboard above uses 3000; the learning test uses 3001) |

</details>

<details>
<summary><b>🗂️ What's in the repo</b></summary>

<br>

```
tradewinds/          game engine, baselines, runner, scoring, gates, debrief, learning test, report + visuals
  agents/            Anthropic and OpenAI-compatible adapters (OpenAI, Gemini, Meta, OpenRouter, Ollama)
  rules.md           the rules prompt every model receives
  pricing.py         list prices used for cost per game (with sources and date)
tests/               determinism, common random numbers, replay and fuzz tests
runs/smoke/          first-pass game logs (replayable)
runs/pass2/          second-pass logs and the lessons each model received
results/             auto-generated charts, leaderboard data and metrics.md
discussion/          the 3-round design debate and the final spec
build/               build plan, interface contract and verification log
web/                 standalone web game (frontend + server + frozen engine copy), deployable on its own
prompts/, launch.sh  the multi-agent setup that designed and built this
```

</details>

<details>
<summary><b>🤖 How it was built</b></summary>

<br>

Shipwreck was designed and built by a small team of AI agents: one Opus leader and three Sonnet agents covering game
design, benchmark methodology, and feasibility and verification. They debated the design over three rounds
([`discussion/`](discussion)), then built it in parallel against a frozen interface contract, with one agent acting as an
independent verifier ([`build/`](build)). Balance was tuned by changing numbers only, never by adding mechanics, and the
baselines and settings were frozen before a pre-registered acceptance run.

</details>

<details>
<summary><b>⚠️ Known limitations</b></summary>

<br>

- **Resolution:** at 80 seeds, only score gaps of about 0.25 or more are reliable. Games diverge early and compound.
- **Risk beats information:** most of the careful heuristic's edge over greedy comes from avoiding sinking. The value
  of information handling is small; strengthening it is the main v1.1 goal.
- **Narrow gates:** G1 passed by 0.006 over its threshold, and G4 is close to its 40% limit.
- **Effort isn't equal across providers:** every model ran at `medium`, but each provider calibrates that differently.
- **Time depends on the provider:** wall-clock time includes API latency and load. Output tokens are the reproducible
  measure of thinking effort.

</details>
