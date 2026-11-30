# Round 1: researcher-2 (benchmark methodology)

**Question:** how do we turn a game into a fair, reproducible, and meaningful test of AI decision-making?

**Short answer:** run the world on **logical time, not wall-clock time**. Keep **world randomness separate from
agent actions**, so every model sees the same weather, prices, and rivals whatever it does. Score
**normalized net worth over many paired seeds**, and report baselines and confidence intervals with it. The
rest of this note gives the details.

The examples use a *Pirates!*-like sailing and trading world, because that is what the brief names. The protocol itself does not depend on the genre.

---

## 1. Proposed evaluation protocol

### 1.1 Episode shape
- One episode is **one captain's career**: a fixed horizon of **T = 360 world ticks** (1 tick = 1 game day).
  The model makes about **80 to 150 decisions**, because many actions last several ticks (a voyage, a refit).
- The episode ends at T, when the ship sinks and the captain has no money for a new one, or when the captain retires (an action the model may choose).
- **Decision points** happen when the agent is idle (in port, or at sea between legs). They also happen
  when an **interrupt** fires: a sail on the horizon, a storm front, or a market alert the agent subscribed to.
  Interrupts are what make it "real-time": the world keeps moving during multi-tick actions, and the agent
  has to react to what changed.

### 1.2 Reproducibility: seeded randomness
Use **counter-based, per-stream RNG**, not one global `random.Random(seed)`:

```
rng(stream, *keys) = PCG64/Philox keyed by hash(master_seed, stream, *keys)
streams: "map", "weather", "market", "rivals", "events", "combat", "rumors"
```

- **Exogenous streams** (weather, market shocks, rival movement, world events) are keyed only by
  `(seed, stream, tick, entity_id)`. They **never consume randomness because of what the agent did**. So
  in seed 17, a hurricane hits Port Vell on day 143 for every model, whatever route the model took.
  This is the **common random numbers** method from simulation studies. It removes most of the
  between-model variance that has nothing to do with skill.
- **Endogenous outcomes** (combat dice, trade negotiation, boarding) are keyed by
  `(seed, "combat", tick, encounter_id, action_hash)`. Two models that make the same choice in the same
  situation get the same outcome.
- **Reactive rivals** (a rival who chases you because you attacked their ally) are deterministic functions
  of world state plus their own keyed stream. Same state gives the same rival behaviour.
- Log every episode as `(seed, engine_version, [observation_hash, action]*)`. A replay must reproduce the
  run bit-for-bit, and CI should test this.
- Pin `engine_version` in the results. A rules change invalidates comparisons across versions.

### 1.3 Real-time pressure (the core design question)
**Do not use wall-clock time as the headline metric.** Provider latency, rate limits, batching, region, and
time-of-day load all change wall-clock speed. A wall-clock benchmark measures infrastructure as much as
reasoning, and it cannot be reproduced.

I propose **three clock modes**. The headline score uses Mode B.

| Mode | How the world advances | Use |
|---|---|---|
| **A: Turn-based** | World is frozen while the model thinks; each action has a fixed tick cost | Debugging; the pure "decision quality" ceiling |
| **B: Thinking-cost clock (headline)** | World advances by `ceil(output_tokens / K)` ticks *while deciding*, plus the action's own cost. Reasoning tokens count. | Real-time pressure that is still deterministic and reproducible from the log |
| **C: Wall-clock** | World advances 1 tick per N seconds of real latency | Reported separately as a "deployment realism" number, never mixed into the headline |

Mode B (for example K = 400 tokens per hour of game time, with 24 hours per tick at sea and finer steps in combat) makes
"thinking longer" a real trade-off. A model that writes 8k reasoning tokens during a chase lets the
pursuer close distance. The penalty is a deterministic function of what the model produced, so the log replays it exactly.

**Fairness of Mode B:** it penalizes verbose models and models with hidden reasoning, which is the
intended trade-off. Two caveats. (a) Tokenizers differ between providers, so count **normalized
tokens**: characters / 4, or one reference tokenizer applied to the visible output plus the reported
reasoning-token count. (b) Some APIs do not report reasoning tokens. Those models run with reasoning
disabled or a fixed budget, and this is noted in the results table.

**Stale information inside a decision.** This is the second real-time mechanic, and it works in every mode:
- The observation shows quotes **as of the observation tick**. The action **executes at the commit tick**
  (`observe_tick + thinking_ticks + travel`). Prices drift in between, so the agent should use limit
  orders or tolerances:
  `{"action":"sell","good":"sugar","qty":40,"min_price":22}`. If the price falls below `min_price`, the
  order fails cleanly. That is not an error; it is the order working as designed.
- Remote port prices are shown **with their age** (`"sugar": {"price": 31, "age_days": 9}`). Information
  gets more stale with distance, which rewards models that reason about how reliable their information is.

### 1.4 Observation design
A **compact JSON** observation of about **0.8k to 1.8k tokens per turn** (the example below is about 750 tokens). A static rules block of about 3k tokens is sent once and
prompt-cached. Example:

```json
{
  "tick": 143, "clock_mode": "B", "ticks_remaining": 217,
  "captain": {"gold": 4120, "reputation": {"spain": -12, "england": 30, "merchants": 8}, "crew_morale": 0.71},
  "ship": {"class": "brig", "hull": 0.82, "sails": 0.95, "cannons": 12, "crew": 58, "crew_max": 80,
           "cargo_used": 140, "cargo_max": 200, "cargo": {"sugar": 90, "rum": 50}, "provisions_days": 11},
  "position": {"at_port": null, "sea_zone": "windward_passage", "xy": [412, 288]},
  "wind": {"dir_deg": 70, "knots": 18, "forecast_24h": "rising, 70% storm"},
  "visible_ships": [
    {"id": "s-913", "type": "merchant_galleon", "flag": "spain", "dist_nm": 9.5, "heading_deg": 200,
     "est_strength": "weak", "est_cargo": "heavy"},
    {"id": "s-207", "type": "frigate", "flag": "spain", "dist_nm": 21, "heading_deg": 250, "est_strength": "strong"}
  ],
  "known_prices": {
    "port_vell": {"sugar": {"buy": 18, "sell": 31, "age_days": 9}, "rum": {"buy": 40, "sell": 55, "age_days": 9}},
    "santa_ora": {"sugar": {"buy": 15, "sell": 24, "age_days": 2}}
  },
  "rumors": [{"text": "Treasure fleet leaves San Celo ~day 150", "source": "tavern", "reliability": "low"}],
  "recent_events": ["d141 storm damaged sails -5%", "d142 rival 'Vane' sighted near Port Vell"],
  "interrupt": {"reason": "sail_sighted", "ids": ["s-913", "s-207"]},
  "notes": "Plan: sell rum Port Vell, avoid Spanish frigates until rep fixed.",
  "last_action_result": {"ok": true, "msg": "Set course to port_vell, ETA 3d"}
}
```

Design rules:
- **Hidden information:** exact rival cargo and strength (only estimates are shown), current prices at
  ports the agent is not in, event schedules (only rumors with a reliability tag), and the RNG. This
  keeps planning under uncertainty in the test without making it a guessing game.
- **No full history in the prompt.** Show the last 5 to 10 events, plus a **model-writable `notes` field capped at about 400
  tokens** that persists between turns. This measures whether the model maintains its own plan, which
  is part of long-horizon decision-making, and it keeps context growth flat. An optional "full transcript"
  ablation can show how much memory matters.
- **Bounded lists:** at most 6 visible ships and at most 8 known ports, sorted by relevance, so the token cost does not
  grow with the size of the world.
- **The same text for every model.** No provider-specific prompts. Tool schemas use the plain JSON Schema
  subset that every major API supports.

**Budget estimate:** see §5 for the full cost table. In short, about 120 decisions × about 1.5k fresh + 3k cached
input tokens per decision, which comes to roughly $60 per mid-tier model (about $300 for top-tier models) for the full 50-episode run. 360 decisions would cost three times as much,
which is one more reason for multi-tick actions.

### 1.5 Action interface
Use **one tool, `act`, with a discriminated union** over about 12 to 15 verbs. Do not use free text.

```json
{"action": "sail_to", "target": "port_vell", "on_sight": "interrupt"}
{"action": "intercept", "ship_id": "s-913"}
{"action": "evade", "from": ["s-207"]}
{"action": "buy", "good": "sugar", "qty": 60, "max_price": 19}
{"action": "sell", "good": "rum", "qty": 50, "min_price": 52}
{"action": "repair"} / {"action": "recruit", "n": 20} / {"action": "provision", "days": 30}
{"action": "combat", "maneuver": "broadside|rake|board|flee", "target": "s-913"}
{"action": "wait", "ticks": 2}
{"action": "update_notes", "text": "..."}   // free; may be combined with one world action
{"action": "retire"}
```

- The observation includes **`legal_actions`**, a short list of verbs with valid targets (for example, the
  ports you can sail to and the goods you can sell here). Pass-through validation still runs. The point is
  to measure decisions, not knowledge of the API.
- **Invalid action** (schema error, illegal target, unaffordable): the action does not execute, a
  deterministic **1-tick penalty** applies, and the next observation explains the error in
  `last_action_result`. **No silent fixing.**
- **Unparseable or missing tool call:** one retry with the error message. If it fails again, the action is a
  `wait 1` and is counted. After 5 consecutive failures the episode is aborted and logged as `harness_failure`. These are
  reported separately from game losses, so one bad API day does not look like bad reasoning.
- **Transport errors** (timeouts, HTTP 5xx) are retried by the harness and **do not cost ticks** in
  Modes A and B. They are logged only.

### 1.6 Scoring
**Primary metric: normalized net worth at end of episode.**

```
net_worth = gold + Σ cargo × reference_price + ship_value(hull) + 0.5 × fleet_value − debt
score     = (NW_model − NW_random) / (NW_reference − NW_random)        # per seed
```

- `NW_random` comes from a uniform random legal-action agent (mean of 10 runs per seed).
- `NW_reference` comes from a **scripted strong baseline**: a greedy trade-route plus avoid-danger
  heuristic. Optionally it also comes from an MCTS agent that cheats with full information, giving an upper bound.
  Normalizing per seed removes the "easy seed vs hard seed" variance, as Atari's human-normalized
  score does.
- `reference_price` is a fixed per-seed basket, so a model cannot inflate its terminal value by buying
  into a spiked market on the last tick.
- **Death** gives the net worth at death (no "respawn"), floored at 0. So survival is built into the main
  metric rather than added as a separate bonus.

**Secondary metrics (reported, not combined into the primary):**
| Metric | Why |
|---|---|
| Survival rate (alive at T) | Risk management |
| Max drawdown (worst drop in net worth) | Risk management under volatility |
| Invalid-action rate, parse-failure rate | Interface competence, kept separate from strategy |
| Normalized tokens per decision; ticks lost to thinking (Mode B) | Speed/quality trade-off |
| Wall-clock latency p50/p95 | Mode C only; informational |
| **Consistency:** replay 20 frozen decision states 5× each and measure action agreement | Stability; also detects reliance on temperature |
| **Situational probes:** scripted states (for example "frigate closing, hull 30%") with known-best actions | Targeted, interpretable diagnosis |
| Reputation and objectives reached (optional) | Supports a richer story, but not scored |

**Seed plan and statistics:**
- **Dev seeds (public, 10):** for prompt and harness debugging and for leaderboard participants.
- **Test seeds (private, 30):** headline results. Rotate them each benchmark release to limit overfitting.
- **Every model runs the same seeds** (paired design). Run 2 repeats per seed at the provider's default or a
  fixed temperature (T = 0 is not deterministic on every provider anyway).
- Report the **interquartile mean (IQM) and mean of the per-seed normalized score, with 95% bootstrap CIs**
  (resampling seeds). Compare models with a **paired test on per-seed differences** (paired bootstrap or
  Wilcoxon signed-rank). Report probability of improvement P(A > B) as in rliable (Agarwal et al. 2021).
- **Pilot first:** run 2 models × 10 seeds, measure per-seed variance, then choose the number of seeds needed
  to detect a 0.1 normalized-score difference. I expect 30 to 50 seeds.

### 1.7 Failure modes and countermeasures
| Failure mode | Example | Countermeasure |
|---|---|---|
| **Degenerate safe strategy** | Never leave port; or never sail and just "wait" until T | The random and greedy baselines anchor the score at 0; a do-nothing agent scores ≈ 0. Provisions and wages make idling lose money slowly. |
| **Exploit loops** | Buy and sell the same good repeatedly in one port to exploit rounding; reload a combat state | Bid/ask spread, price impact (`price += k·qty`), and fuzz-testing the economy with an RL or scripted exploit-search agent before release |
| **Terminal-value gaming** | Dump everything into the highest-valued good on day 359 | Fixed reference prices for terminal valuation; liquidity-adjusted valuation of cargo |
| **Memorization / contamination** | Recall of *Pirates!* or the public seeds | Procedural map, names, goods, and price tables per seed; **no real Pirates! mechanics or names**; private test seeds |
| **Safety refusals** | A model refuses to "attack" or "plunder" | Neutral wording ("intercept", "seize cargo", letter-of-marque framing); measure refusal rate; consider a variant with no violence (smugglers vs. customs) |
| **Harness/format failure mistaken for reasoning failure** | Tool-call quirks of a provider | Same schema for all, `legal_actions`, retries, separate `harness_failure` bucket, adapters tested on dev seeds |
| **Context overflow / drift** | Long transcripts | Bounded observation plus notes; no transcript by default |
| **Prompt sensitivity** | Score changes with a reworded system prompt | Fix a canonical prompt; run a 3-paraphrase ablation and report the spread |
| **Provider nondeterminism** | Same seed, different run | Repeats per seed; treat as variance, report it |
| **Information leak through the engine** | Error messages reveal hidden state ("can't intercept: ship has 40 cannons") | Audit every message string for hidden fields |

---

## 2. Design choices that most affect validity

1. **Logical clock (Mode B) instead of wall-clock time.** This is the biggest decision. Wall-clock "real time"
   is what the brief literally describes, but it turns the benchmark into a measure of API latency and makes
   results impossible to reproduce. A token-cost clock keeps the property that matters (thinking costs
   game time, and the world changes during a decision) and stays deterministic and replayable. Stale quotes
   and execution at the commit tick add real-time pressure even in turn-based mode.

2. **Separating world randomness from agent actions (common random numbers).** Without this, a model's first
   action perturbs the RNG and every later event differs. Two models on "seed 17" then play different
   games, and variance swamps skill differences, so 30 seeds would not be enough. With keyed streams,
   paired comparisons become much tighter. This has to be built into the engine from day one; it cannot be
   retrofitted.

3. **Per-seed normalized score with built-in survival and fixed terminal valuation.** Raw gold is fragile:
   seeds differ in difficulty, terminal liquidation can be gamed, and a "survival" bonus double-counts or
   invites cowardice. Normalizing against random and scripted baselines on the same seed makes scores comparable
   and immediately shows degenerate strategies (score ≈ 0) and broken seeds (baseline variance).

(Close fourth: **bounded observation plus a model-written notes field.** It controls cost and turns memory into
a measured skill instead of an accident of context length.)

---

## 3. Genre and mechanic fit

**Good fit for this protocol:**
- **Trade and logistics under uncertainty** (the Pirates! trade loop, merchant sim): continuous score, stale
  prices, risk/return trade-offs, a long horizon. ✅ Strongest core.
- **Navigation with weather and pursuit at the strategic level** (choosing routes and when to engage or
  avoid): this is where the thinking-cost clock gives meaningful pressure.
- **Abstracted, menu-driven combat** (choose a maneuver per round from 4 options, resolved with keyed dice): it
  tests risk assessment without twitch skill.
- **Reputation and faction systems with delayed consequences:** these test long-horizon reasoning.
- **Roguelike resource management** (provisions, crew morale, repairs): many small trade-offs, easy to score.

**Poor fit:**
- **Twitch or real-time-control mechanics** (steering a ship in continuous combat, aiming, fencing
  duels as in the original *Pirates!*): these measure latency and motor control, not decisions. Abstract them
  into discrete choices.
- **Pixel or visual-only state:** this adds a vision confound; keep everything symbolic.
- **Huge-state 4X games** (dozens of units): the observation explodes past the token budget.
- **Multi-LLM adversarial or social play** (models as rival captains against each other): this is
  non-stationary, and the score depends on who is in the pool. It is a fine *separate* track, but not the headline.
- **Well-known games with fixed content** (chess, real Pirates! maps): these are contaminated by training data.
- **Sparse binary win/lose games:** they need far more seeds to tell models apart. Prefer a continuous score.

**Recommendation for the team:** a *Pirates!*-*inspired* **trade, route, and risk sim**. It needs a procedural
archipelago, a stochastic economy with stale information, keyed weather and rival fleets, interrupt-driven
decisions, abstract tactical combat, and scoring on normalized net worth over 30+ paired private seeds using the
thinking-cost clock.

---

## 4. Position on real-time (answer to the leader's round 1 question)

**I choose a turn-based world that advances between decisions, with a deterministic thinking-time cost
(Mode B). I reject wall-clock ticks for the scored benchmark.**

Reasons:
1. **Determinism (criterion 1).** With wall-clock ticks, the same model on the same seed gives different
   trajectories depending on server load. Two models cannot be compared, because a slow API is
   indistinguishable from slow reasoning. Under Mode B, the trajectory is a pure function of
   `(seed, actions, normalized output token counts)`. All three are logged, so replay is exact.
2. **The real-time property survives.** The world still changes during a decision. Thinking costs
   `ceil(tokens/K)` game-hours, execution happens at the commit tick with stale quotes, and interrupts fire during multi-tick actions. What
   we remove is only the noise, not the pressure.
3. **Fairness is explicit and tunable.** K is one published constant. We can report the results at K = ∞ (pure
   turn-based, Mode A) alongside the headline, which shows how much each model loses to "thinking time". That is a
   useful diagnostic in its own right.
4. **Cost and engineering.** Wall-clock ticks need a concurrent sim loop, timeouts, and per-provider latency
   calibration. Turn-based is a plain `step(action) -> obs` function, so v1 is smaller.

The single risk is that providers report reasoning tokens inconsistently. Mitigation: count only the visible output plus
reported reasoning tokens, normalize by characters, and for providers that hide reasoning, fix their reasoning budget and
mark it in the table.

## 5. Concrete case: information flips the best action (criterion 2)

Seed 17, tick 143. The agent is at sea with 90 sugar, two days from Port Vell (quote: sell 31, 9 days old)
and three days from Santa Ora (sell 24, 2 days old).
- **Observation at t = 143:** best action is `sail_to port_vell`. Expected value is 90 × 31 = 2790, against
  90 × 24 = 2160 at Santa Ora.
- **Interrupt at t = 144 (during the voyage):** a rumor arrives ("sugar glut at Port Vell"). The Spanish
  frigate s-207 changes heading toward the Port Vell approach (est. strong; we have −12 Spanish
  reputation, so it will attack). The wind shifts to 250°, a head wind for Port Vell (+1 day).
  - Port Vell now: expected price drop to about 22, about 35% chance of interception (expected loss of cargo plus hull ≈ 1500),
    one more day of provisions. EV ≈ 90 × 22 × 0.65 − 0.35 × 1500 ≈ 760.
  - Santa Ora: about 2160 and safe, with a tail wind.
  - **The best action flips to `sail_to santa_ora`.** A model that ignores the interrupt, or that thinks for
    8k tokens (+2 hours, frigate closes 6 nm), does measurably worse.
- In the engine, this scenario is not hand-placed. It arises from the keyed exogenous streams. I propose
  that the test suite **checks automatically that flips happen**: for each seed, count decision points where a full-information
  oracle's best action changes between observation and commit. The target is at least 15% of decisions. If it is lower, the
  information mechanics are decoration and need tuning.

## 6. Skill separation (criterion 3)

| Agent | Expected behaviour | Expected normalized score |
|---|---|---|
| Random legal | Buys and sells randomly, wanders into frigates, runs out of provisions | 0 (definition) |
| Do-nothing | Waits in port; wages and provisions drain about 2% of net worth per 10 days | about −0.1 to 0 |
| Greedy (sell where the last known price is highest, avoid ships labelled "strong") | Profitable, but trades on stale prices and gets caught in gluts and storms | 1.0 (definition of the reference) |
| Careful planner | Discounts stale quotes, re-plans on interrupts, sets limit prices, keeps a reserve for repairs | 1.3 to 1.8 (target) |
| Full-information MCTS oracle | Upper bound | about 2.0 to 2.5 |

**Variance check:** the per-seed score is normalized, so seed difficulty mostly cancels. With common random numbers, the
paired per-seed difference between two agents has much lower variance than either agent's raw score. Acceptance test
before release: across 40 seeds, the 95% CI on (greedy − random) and (oracle − greedy) must each exclude 0 with
at least a 3× margin. If it does not, increase the economic signal (spreads, volatility) before adding seeds.

## 7. How many seeds for a stable ranking

- Expected per-seed standard deviation of the normalized score: about 0.35 (to be checked in the pilot). The paired-difference standard deviation
  between two LLMs is about 0.25, because common random numbers remove shared seed difficulty.
- Detecting a 0.10 difference at α = 0.05 with 80% power: n ≈ (2.8 × 0.25 / 0.10)² ≈ **49 seeds** ≈ 50.
  Detecting a 0.15 difference needs **about 22 seeds**.
- **Plan: 40 private test seeds × 1 repeat for the headline, plus 10 seeds × 3 repeats to estimate provider
  nondeterminism.** If the pilot standard deviation comes in higher, add seeds, not repeats, because seeds carry more information per
  run than repeats.
- **Ranking stability check:** bootstrap the seeds 1000 times and report how often each pair of models swaps order.
  Only claim "A > B" when it holds in at least 95% of resamples.

## 8. Cost (criterion 6)

| Item | Value |
|---|---|
| Decisions per episode | about 120 (360 ticks, multi-tick actions + interrupts) |
| Input per decision | about 3k cached (rules + schema) + about 1.5k fresh (observation + notes) |
| Output per decision | about 300 visible (tool call + short rationale); reasoning models more |
| Per episode | 360k cached + 180k fresh input + 36k output |
| Per model (50 episodes) | 18M cached + 9M fresh input + 1.8M output |
| Price at about $3/M input, $15/M output, cache at 10% | ≈ $5.4 + $27 + $27 ≈ **$60 per model** (frontier mid tier); about $300 for top-tier models |
| 6 models | ≈ $0.4k to $1.5k per full benchmark run |

That is affordable. The biggest lever is the number of decisions, so multi-tick actions and interrupt-only
decision points at sea matter for cost as well as design.

## 9. Buildable v1 (criterion 5): headless engine modules

| Module | Purpose | Approximate LOC (Python) |
|---|---|---|
| `rng.py` | Keyed streams (`numpy.random.Philox` on `hash(seed, stream, keys)`) | 60 |
| `worldgen.py` | Procedural archipelago: 12 ports on a 64×64 grid, goods, base prices | 200 |
| `economy.py` | Mean-reverting prices + keyed shocks, spread, price impact | 150 |
| `weather.py` | Wind field (direction/speed random walk), storms | 100 |
| `actors.py` | 8 to 15 NPC ships with simple scripted goals (trade, patrol, hunt) | 250 |
| `combat.py` | 4-maneuver abstract resolution with keyed dice | 150 |
| `engine.py` | `reset(seed) -> obs`, `step(action, thinking_tokens) -> obs, done`, interrupts, validation | 300 |
| `observe.py` | Builds the bounded JSON observation, legal actions | 150 |
| `harness/` | Provider adapters, retries, logging, replay check | 300 |
| `baselines.py` | Random, do-nothing, greedy agents | 150 |
| `score.py` | Normalization, bootstrap CIs, paired tests | 150 |
| **Total** | | **about 2k LOC; 3 to 5 days for one engineer** |

The full-information MCTS oracle is phase 2. It is not needed to start scoring, because the greedy agent is the reference.

## Open questions for the leader / other researchers
- Should combat be its own sub-loop with finer ticks (each round = 1 hour), or resolved in one decision?
  Sub-loops raise decision count and cost, but they give the thinking clock the most bite.
- Should we ship a non-violent variant (smuggling or trading only) to remove safety-refusal confounds?
- Which reference agent do we commit to building in phase 2? I propose a greedy heuristic first, then MCTS with full information as the
  upper bound.
