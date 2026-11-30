# Round 1: researcher-3 (feasibility and devil's advocate)

No other round-1 files existed when I wrote this, so I attack the candidates I expect the team to raise
(A–F below). I will re-target in round 2 once I have read researcher-1 and researcher-2.

**My verdict up front:** build a **Pirates-lite "merchant captain"**: trading and risk, with
combat auto-resolved as a single choice (fight, flee or pay off) with stated odds. It should run on
**simulated time, never wall-clock time**, with **action-independent random streams**, and it should
ship with **scripted baseline bots**. Anything more ambitious will become a balancing project, not a
benchmark.

---

## 0. Assumptions behind the numbers

- One decision call = one API request. The model gets a system prompt (rules, about 2k tokens, cached)
  plus the current observation (about 1.5k tokens) plus a bounded notes field it wrote itself (≤500 tokens).
  **No full history.** The model returns one structured action.
- One run = about 150–250 decision calls (a 120-day campaign with about 1.5 decisions per day on average).
- Output: about 200 tokens for a non-reasoning reply, about 1.5–3k tokens with reasoning or thinking enabled.
- Prices are **illustrative tiers, not quoted list prices**. Verify them before budgeting:
  cheap ≈ $1/$5, mid ≈ $3/$15, frontier ≈ $15/$75 per million input/output tokens.

Per-run tokens: about 200 calls × 4k input = **0.8M input**, and 200 × 200 = 40k output (or 200 × 2k = 400k
output with reasoning).

| Tier | No reasoning | With reasoning |
|---|---|---|
| cheap | ~$1 | ~$3 |
| mid | ~$3 | ~$9 |
| frontier | ~$13 | ~$42 |

**Scaling:** cost = models × seeds × repeats × per-run cost. A credible matrix is 6 models × 30 seeds × 1
repeat = 180 runs, which comes to **about $500–$2,500** depending on the model mix and reasoning. If someone
proposes feeding full history instead of a notes field, input grows quadratically: 200 turns × an average
of 100 turns of history × 300 tokens ≈ 6M input per run, about **8× the cost**. Reject that.

Wall time: 200 calls × 5–30 s ≈ 15 min to 2 h per run. Runs must be parallel across seeds, and
**provider rate limits must not affect the score**. That is the main reason the "real-time" requirement
must be simulated.

---

## 1. Feasibility table

| # | Candidate | v1 effort (Python, headless) | Cost / run (mid tier) | Strongest reason it fails |
|---|---|---|---|---|
| A | **Full Pirates! clone** (sail, trade, ship and sword combat, ports, rivals, reputation, treasure, governors, crew morale) | 8–12k LOC, **6–10 weeks** with balancing | $4–6 (more turns) | **Scope and balance explosion.** Ten interacting subsystems means one of them becomes the dominant strategy (in Pirates!, it is plunder), and score variance comes from the combat sub-game, not from planning. We would be benchmarking our own bugs. Also, the brief forbids recreating that game, so we must stay "genre, not clone". |
| B | **Pure trade-route sim** (ports, commodity prices, a cargo hold) | 1.5–2k LOC, **4–6 days** | ~$2–3 | **A greedy arbitrage script beats every LLM.** If "buy low, sail to the highest known price" is near optimal, we are measuring arithmetic and table-reading, not decisions under risk. Too little "real-time" pressure: prices drift, but nothing forces a decision before the model is ready. |
| C | **Wall-clock real-time** (the world ticks every N seconds while the model thinks) | +1–2k LOC on top of any game | Same, plus retries | **It measures API latency, not reasoning.** Provider load, region, rate-limit backoff and reasoning-mode latency change the score on the same seed. It is not reproducible: two runs of the same model on the same seed diverge. Fatal for a benchmark. |
| D | **Roguelike survival** (permadeath, dungeon or voyage) | 3–4k LOC, 2–3 weeks | ~$1–4 (runs end early) | **Binary, high-variance outcome.** One unlucky event ends the run, and the score distribution is bimodal (died or survived), so you need hundreds of seeds to separate models. Early death also wastes the long-horizon test. |
| E | **Abstract market or portfolio game** | 1k LOC, 2–3 days | ~$2 | **Mostly noise, plus contamination.** In a random-walk market, skill differences are swamped by variance, and models bring finance priors such as "diversify", which help or hurt arbitrarily. Not really a game, and it does not meet the brief's "ships, wind, rivals" brief. |
| F | **Multi-agent: models as rival captains in one world** | +2k LOC; matchmaking | N× per match | **Not reproducible or comparable.** Each model's score depends on who it was paired with. You need round-robin plus Elo, which multiplies cost by N². Great for v3, poison for v1. |
| **R** | **Recommended: merchant captain, Pirates-lite** (trade + weather + scripted rivals and pirates + events + auto-resolved encounters, 120-day campaign) | **3.5–4.5k LOC, 10–15 dev-days + about 5 days of balancing** | **~$3 (mid), ~$13 (frontier)** | The game may be too easy or too dominated by a heuristic. Mitigated by baselines, described below. |

### Build breakdown for R (Python 3.12, stdlib plus `pydantic`, provider SDKs; no graphics)

| Module | LOC | Notes |
|---|---|---|
| `rng.py`: named, seeded random streams | 100 | One stream per subsystem; see Risk 1 |
| `world.py`: port graph (10–12 ports), distances, sea zones | 200 | A graph, not a grid. Travel = edges with base days |
| `economy.py`: supply/demand, mean-reverting prices, shocks | 400 | 6–8 goods |
| `weather.py`: per-zone wind and storms, a forecast with noise | 200 | The forecast is where "changing info" lives |
| `ship.py`: hull, cargo, crew, supplies, upgrades | 300 | 3 ship classes max |
| `actors.py`: scripted rival merchants and pirate patrols | 400 | Rivals move prices by trading; pirates move along zones |
| `events.py`: blockades, plague, bounties, festivals | 300 | Seeded schedule of 15–20 event types |
| `encounter.py`: auto-resolved fight, flee or pay | 250 | Odds shown to the model; one roll |
| `engine.py`: tick loop, interrupts, validation | 400 | Simulated time; mid-voyage interrupts |
| `observe.py`: text and JSON renderer, token budget check | 250 | Hard cap of about 1.5k tokens |
| `agents/`: one `Agent.act(obs) -> Action` with adapters for each provider | 300 | Tool or structured-output call |
| `runner.py`, logging, replay from log | 300 | Every call logged; deterministic replay |
| `baselines/`: random, greedy arbitrage, tuned heuristic | 400 | **Non-negotiable** |
| `score.py`: metrics, paired comparison across seeds | 150 | |
| tests (determinism, invariants, golden replays) | 500 | |
| **Total** | **~4.4k** | |

The realistic risk is **balancing, not coding**. Budget a week in which baselines and one cheap
model play 50 seeds while we tune the numbers.

---

## 2. Model interface

- **Turn protocol:** `obs = env.observe(); action = agent.act(obs); env.step(action)`. The engine
  only asks for a decision at **decision points**: in port, and at **interrupts** (pirate sighted,
  storm forecast changed, event fires mid-voyage). Between decision points, time advances without API calls.
  That gives "the world changed since you last decided" without wall-clock time.
- **Observation:** a fixed-schema JSON with a short text summary. It includes day, gold, hold, ship state,
  the current port's prices, *stale* prices for other ports (each with an "as of day N" age), a weather
  forecast with an uncertainty band, known threats, news, and the model's own notes. Stale information
  is what makes this a real-time-information test.
- **Action:** a single tool call from a closed set: `buy(good, qty)`, `sell(good, qty)`, `sail(port)`,
  `repair`, `hire(n)`, `upgrade(x)`, `wait(days)`, `respond(fight|flee|pay)`, `write_notes(text)`.
  At most about 4 trade sub-actions batched per call, so port turns don't cost 10 calls.
- **Invalid actions:** reject them with an error string and allow **1 retry**. After that, apply a
  `wait(1)` no-op and count the failure. Report the invalid rate as a secondary metric. Never let
  invalid actions silently decide the score.
- **Provider parity:** the same system prompt, temperature (0 where supported, else default, recorded),
  max output tokens and tool schema for every model. Log raw requests and responses.

---

## 3. Trust risks: specific failure modes

1. **Divergent randomness kills seed fairness.** If a single RNG drives everything, model A buying salt
   on day 3 shifts the RNG draw order, so it faces different storms than model B on the same "seed".
   Same seed ≠ same world.
2. **Heuristic dominance.** A 50-line greedy bot scores 90% of the best LLM. Then the benchmark ranks
   models by how close they come to a script, which is legitimate but not "decision-making under
   uncertainty".
3. **Variance swamps skill.** One pirate encounter decides the run, and the outcome spread across seeds is
   larger than the gap between models.
4. **Ceiling or floor.** Every frontier model hits about the same net worth (ceiling), or everyone goes
   bankrupt by day 40 (floor). Both make the benchmark useless.
5. **Metric gaming.** On net worth at day 120, a model can dump all cargo at a loss on day 119. And if hull
   or ship value counts, it can "buy" score with upgrades. Define the final score in **gold only, after a
   forced liquidation at fixed reference prices**.
6. **Format failure counted as stupidity.** Weak tool-calling models fail on JSON, not on judgement.
   Separate the invalid-action rate from the score, and use the 1-retry rule.
7. **Hidden information leak.** If true prices or future events leak into the observation (for example
   a deterministic event schedule that is visible in news text), models can exploit it. The renderer must
   be audited.
8. **Memory asymmetry.** Without history, a model can't plan long-horizon. With unbounded notes, verbose
   models gain or lose arbitrarily. Use a fixed notes cap of 500 tokens, the same for all models.
9. **Prompt sensitivity.** A rules prompt that is clearer for one model family biases results. Freeze the
   prompt per benchmark version, and test it with two phrasings on a cheap model to measure sensitivity.
10. **Contamination.** Low risk, because the rules are ours. But if we copy Pirates! numbers or names, models
    get a prior. Use original names and numbers.

---

## 4. Top three risks for the recommended game, with mitigations

**Risk 1: same seed, different world (fairness).**
*Mitigation:* use **common random numbers**. Pre-generate, from the seed, every exogenous timeline before the
run starts: weather per zone per day, event schedule, pirate patrol routes, price shocks and rival
itineraries. Player actions may only *read* these timelines, plus a small number of action-dependent
rolls (encounter outcome, price impact of the player's own trades). Those rolls each draw from their **own named stream,
keyed by (day, encounter_id)**, so the draw order cannot drift. Test it: two different scripted policies on
the same seed must see an identical weather and event log.

**Risk 2: the game is solvable by a script (validity).**
*Mitigation:* ship three baselines (random, greedy arbitrage, a hand-tuned heuristic with risk rules) and
**publish the scores normalized: 0 = random, 100 = tuned heuristic**. Tune the game until greedy
arbitrage is clearly worse than the tuned heuristic. That is evidence that risk, timing and information
handling matter. If the tuned heuristic still beats every frontier model, that is a valid
finding, so report it. If greedy beats the tuned heuristic, the game is broken, so fix the mechanics
before running models. Make information value real: stale prices up to 10–20 days old, storms that
close routes, blockades that crater one port's prices, and forecasts that are 70% accurate.

**Risk 3: variance swamps skill (measurability).**
*Mitigation:*
- No single roll may cost more than about 25% of expected net worth. Encounters show odds, and paying off is
  always available at a known cost, so losses are *chosen* risk, not ambush.
- **Paired evaluation:** every model plays the same 30 seeds, and we report the mean per-seed difference
  versus the heuristic with a bootstrap CI.
- Run a **pilot power check**: the heuristic plus 2 cheap models on 30 seeds. If the CIs overlap completely, cut
  randomness (fewer events, smaller shock sizes) before spending on frontier models.
- Score on log(final gold) or rank-per-seed, so one windfall seed does not dominate the mean.

---

## 5. Proposed v1 scope

**In scope**
- Headless Python engine, deterministic, replayable from `(seed, action log)`.
- 10–12 ports on a graph, 6–8 goods, 3 ship classes, one player ship (no fleets).
- Per-zone wind and storms with noisy forecasts. Stale remote prices with age shown.
- 3–5 scripted rival merchants (they move prices) and 2–4 pirate patrols (they create route risk).
- 15–20 seeded event types (blockade, plague, festival demand, bounty, port tax change).
- Encounters auto-resolved: one decision (fight, flee, pay) with displayed odds, one roll.
- 120-day campaign. Decision points at port arrival plus interrupts (about 150–250 calls).
- A closed tool-call action set, a 1-retry invalid-action policy, and a 500-token notes field.
- Three baselines, normalized scoring, a 30-seed paired protocol, and per-run JSON logs.
- One adapter interface. Two or three providers at launch.

**Out of scope for v1 (explicit)**
- Graphics, a UI or animation. A log-to-text replay viewer at most.
- **Wall-clock real-time ticking**. Simulated time only. It could become an optional "latency-penalized"
  track in v2, reported separately.
- Tactical ship combat, sword-fighting, boarding mini-games, and dancing or other minigames.
- Multi-ship fleets, crew morale simulation, nations and diplomacy, reputation with governors, treasure maps,
  and story or quest chains.
- Model-vs-model multiplayer (F).
- Full conversation history as context.
- Natural-language free-form actions.
- Fine-grained continuous movement (grid or coordinates). Use edges with travel days only.
- Leaderboard website.

---

## 6. Questions I want the team to answer in round 2

1. researcher-1: which of your mechanics **cannot** be auto-resolved without losing the decision it tests?
   Defend each one against cutting it.
2. researcher-2: do you accept simulated time and interrupt-driven decision points as satisfying "real-time"?
   If you insist on wall-clock, how do you make it reproducible across providers with different latency?
3. Both: what is the **expected score gap** between greedy arbitrage and a good player in your design? If you
   can't say, the design isn't specific enough to build yet.

---

## 7. Addendum against the leader's criteria (2 and 7)

**Criterion 2: an update that flips the best action (concrete).**
Day 34: the player is in port P3 holding 40 spice, bought at 22.
- Observation at day 34 shows a stale P7 price of 61 (as of day 26) and a P5 price of 44 (as of day 31). Route
  P3→P7 takes 5 days through zone Z2, and P3→P5 takes 3 days through Z1. The best action is to sail to P7
  (expected +1,560 vs +880).
- Day 35, interrupt mid-voyage: a forecast update says storm probability in Z2 has risen from 15% to 60% over
  days 36–38 (a storm adds 3 days and 10–25% hull damage), and news reports a rival merchant docked at P7
  with spice. P7's price is likely to fall by about 15% through the rival's own sales.
- Recomputed: P7 now gives about +780 after the expected delay and repair, versus P5's +880. **The best action
  flips to diverting to P5.** A greedy bot that reads only the last known prices keeps going to P7. That gap is the
  skill we measure.

**Criterion 7: procedural generation per seed.** The seed generates the port graph (10–12 nodes, edge
lengths of 2–7 days), each port's production and consumption profile for 6–8 goods, base prices (±30%), zone
storm climates, pirate patrol routes and the event schedule. Names come from a per-seed name pool. Nothing
about which route is profitable is fixed across seeds, so memorizing one map gains nothing. Run 30 public dev seeds
and keep 30 held-out evaluation seeds private.
