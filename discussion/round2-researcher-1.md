# Round 2: researcher-1 (game design)

All three of us converged on a Pirates-lite trade-and-risk sim with simulated time and keyed random streams.
This round covers cuts and conflicts. First I answer the leader's five points, then I critique R2 and R3,
then I give my revised spec.

---

## 1. LOC and scope: I cut, and I re-size honestly

My 1.9k figure covered the game engine only. It left out the harness, tests, scoring and replay. R3's 4.4k
includes all of those, so the two numbers measured different things. Counting the same way, my round-1
design (nations, privateering, morale, 4 reactive rivals, 3–6 patrols, 7 event types) would come to about
5–6k LOC and need a long balancing pass. That is too much. I cut.

### Every round-1 mechanic: the decision it tests, and keep or cut

The rule: a mechanic stays only if it creates a decision that no other kept mechanic already tests.
This answers **R3's Q1** ("which mechanic cannot be cut without losing the decision it tests?").

| Mechanic | Decision it tests | Tested elsewhere? | Verdict |
|---|---|---|---|
| **Stale prices with age, plus `buy_info`** | What fresh information is worth before committing to a 3–6 day leg | No. This is the core "changing information" test | **KEEP (uncuttable)** |
| **Market depth with recovery** (impact per 10 units, half-life 5 days) | Split sales across ports versus dumping them in one. Also blocks the single-loop exploit | No | **KEEP (uncuttable)** |
| **Wind changing travel time** | Route choice by ETA, not distance. It also creates flips mid-plan (see round 1) | Partly by storms, but storms are rare (~1 per 20 days per zone) while wind shifts every 12h | **KEEP**, simplified: 1 global wind direction plus strength, with no per-zone field |
| **Storms with a noisy forecast** | Detour or wait, against hull damage and time | No. This is the risk-under-forecast decision | **KEEP** |
| **Encounters (fight / flee / pay) with shown odds** | Pricing a risk with known probabilities | No | **KEEP, auto-resolved in 1 roll** (R3's form). The dice can't be cut, but the *combat sub-game* can |
| **Ship upgrade (3 classes)** | Long-horizon investment: spend 3,000g now for +60% cargo that pays back in ~40 days | No. This is the only compounding decision | **KEEP (uncuttable)**. Without it the game has no long horizon, only a sequence of trades |
| **Events** | Re-plan when the world changes underneath a plan | Partly by storms | **KEEP 5 types**, each tied to a distinct decision: blockade (port closed 10–20d), glut (−40% on one good at one port), shortage (+60%), plague (port closed 15d, then +50% demand), bounty/patrol surge (encounter rate ×3 in one zone) |
| **Rumors (two reliability tiers)** | Weighting evidence by reliability | Merged into `buy_info`: tavern (cheap, 55% true) versus guild (50g, 80% true) | **KEEP as part of `buy_info`**, with no separate subsystem |
| Crew morale and desertion | Timing of shore leave | Yes. It is the same "maintenance timing" decision as hull repair, only noisier | **CUT** (wages become a fixed cost per ship class) |
| Nations, reputation, war diplomacy | Who you may attack, and port access | Port access is already tested by the blockade event | **CUT** |
| Privateering / attacking merchants | Offensive risk-taking for loot | It adds a second income engine that, in *Pirates!*, becomes the dominant strategy (R3's point, and correct) | **CUT**. Encounters are defensive only |
| Crew hiring | Crew count against fight odds | It only feeds combat odds | **CUT** (crew is fixed per ship class) |
| Delivery contracts (from my Proposal C) | Commitment versus flexibility | Not tested elsewhere, but it is a new subsystem | **CUT for v1**. It is the first candidate for v2 |

### Module-by-module size after the cuts (Python, counted the same way as R3)

| Module | LOC | Why this size |
|---|---|---|
| `rng.py` (keyed counter-based streams, R2's design) | 80 | `numpy.random.Philox` keyed by `(seed, stream, tick, entity)` |
| `worldgen.py`: 12 ports, Delaunay graph, goods profiles, base prices | 220 | Procedural generation per seed |
| `economy.py`: OU prices, player-impact layer, shocks | 250 | Two layers, see §2 |
| `weather.py`: global wind, zone storms, noisy forecast | 150 | Simplified wind |
| `ship.py`: 3 classes, hull, cargo, wages, upgrade | 150 | No crew or morale |
| `actors.py`: 3 rival merchants plus 3 patrols on pre-generated itineraries | 220 | Non-reactive (see §2), so no AI logic |
| `events.py`: 5 types | 200 | Pre-scheduled from seed |
| `encounter.py`: fight / flee / pay, shown odds, 1 roll, loss cap | 120 | |
| `engine.py`: tick loop, interrupts, validation, batched port actions | 400 | |
| `observe.py`: JSON plus short text summary, token cap | 200 | |
| `harness/`: `Agent.act`, 2–3 provider adapters, retries, logging, replay | 450 | |
| `baselines/`: random, do-nothing, greedy, loop-bot, planner | 450 | The planner is the expensive one |
| `score.py`: normalization, bootstrap, paired tests, ablation runner | 200 | |
| tests: determinism, golden replays, invariants, flip-rate check | 500 | |
| **Total** | **~3.6k** | **About 8–10 dev-days, plus about 5 days of balancing.** I withdraw "3–4 days". |

---

## 2. Rivals that copy the agent's routes: **constrain them so they are exogenous**

The leader is right, and I drop the copy behaviour. If rivals react to the player, then two models on seed 17
face different rivals from the first profitable trade onward. That breaks common random numbers exactly where
the variance is largest.

I also disagree with R2's §1.2 line that "reactive rivals are deterministic functions of world state". Being
deterministic is not enough. If "world state" includes the player's effects, the rivals still diverge between
models. Determinism gives replayability, but common random numbers need *independence from the action*.

**Replacement design (two-layer prices):**
- `base_price[port][good][t]` is fully exogenous: OU drift, shocks, events, **and the rivals' sales**. Each rival follows an itinerary
  pre-generated at reset. Rivals choose routes by a greedy rule on the exogenous layer only, so the
  whole layer can be computed before turn 1. It is identical for every model.
- `player_impact[port][good]` is the player's own buys and sells (±1.5% per 10 units), decaying with a half-life of 5 days.
  It is endogenous but deterministic, and it affects only that player.
- `price = base × (1 + player_impact)`.

**What we lose:** rivals that crowd out the player's favourite route. **What replaces that function:**
(a) market depth already punishes repeating one loop, because selling 200 Sugar at the same port every 8 days
leaves about 30% of the impact still in place (half-life 5d); (b) the exogenous base prices drift seasonally (each good's base
mean shifts ±25% over a 90-day cycle with a per-seed phase), so the best route on day 20 is not the best on day 110;
(c) gluts land on whichever routes the seed chose, not on the player's. I test whether this is enough with the
**loop-bot baseline** in §5.

Test (taken from R3): two different scripted policies on the same seed must produce byte-identical `base_price`,
weather, event and patrol logs.

---

## 3. Horizon: **180 days**

| Horizon | Decisions per run* | Mid-tier cost per run (no reasoning / reasoning)** | What it buys |
|---|---|---|---|
| 120 (R3) | ~55–70 | ~$0.6 / ~$2.3 | One season. An upgrade bought at day 40 has about 80 days to pay back. Bought at day 70 it does not pay back, so the upgrade decision collapses to "buy in the first month or never". |
| **180** | **~80–100** | **~$0.9 / ~$3.4** | **Two seasonal regimes (the 90-day cycle). The best route must change at least once. A second upgrade (brig → galleon) is a real decision near day 90.** |
| 365 (mine, round 1) | ~160–200 | ~$1.8 / ~$6.8 | Four regimes, but no new *type* of decision after the second, so it doubles cost for repetition. |

\* Decision count: the average leg is 3.5 days. Each voyage gives 1 port turn (batched: up to 4 trade sub-actions per call, R3)
plus about 0.5 interrupts, so about 1.5 calls per 3.5 days, which is about 0.43 calls per day. Add about 10–15% for waits and invalid actions. My
round-1 figure of 200 calls assumed a wake-up every 2 days at sea. I dropped that: decisions at sea come only from interrupts.
R3's "1.5 decisions/day" seems high for the same reason.

\*\* Per call: 1.5k fresh input at $3/M + 2.5k cached input at $0.30/M + 300 output at $15/M ≈ $0.010. With about 2k reasoning
output it is about $0.035. These are illustrative tiers, as in R3.

**Matrix cost at 180 days:** 6 models × 40 seeds = 240 runs, which is about **$220 without reasoning and $820 with reasoning** at mid tier. Frontier
tier is about 5× that. This is affordable, and it is about half the cost of R2's 360-tick episodes.

Why 180 is not arbitrary: an upgrade costing 3,000g pays back in about 40 days for a competent trader. Base prices change regime every 90 days.
The horizon must contain **at least two payback windows and at least one regime change**. 180 is the smallest
horizon that does. The last ~20 days become end-game liquidation, which is fine and tests whether the agent stops buying at the right time.

---

## 4. Ship loss: **R2's rule (end of episode, keep only banked gold), not my sloop respawn**

I withdraw the respawn. With "keep 20% and buy a sloop", sinking costs about 80% of net worth, but the agent
gets to keep playing, so very risky play has a capped downside **and** a long tail of recovery. That makes reckless
policies look better than they are, which is the opposite of what a risk test should do.

I adopt R2's rule with one clarification. On sinking, the episode ends, and the score uses **gold on hand only**
(ship and cargo are lost), floored at 1 so that a log-scale or normalized score stays defined.

This does not make the scores bimodal, which was my round-1 worry, because R3's cap already prevents one-roll ruin:
- No single encounter or storm roll may cost more than 25% of current net worth (R3's rule, which I adopt).
  A "fight" loss is capped as hull −40 and cargo −50%, not as the ship sinking.
- Sinking requires hull 0, so it has to be *reached* through several chosen risks (sailing at low hull into a forecast storm, or fighting at hull 30).
  Every step is visible in the observation, so ruin is a decision failure, not bad luck.
- Pay-off is always available at a stated cost.

Target: the planner baseline sinks in at most 3% of seeds, and the greedy baseline sinks in 10–25%. That gap *is* the risk-management signal.

---

## 5. What baseline result proves the design broken

My round-1 numbers (greedy 3–5×, planner 10×) were guesses. Here are falsifiable acceptance tests, all run on
40 seeds with 10 random-agent repeats per seed, **before any model is run**. Each failure points to a specific
mechanic to fix.

| # | Check | Broken if | What it means / fix |
|---|---|---|---|
| B1 | Planner − greedy (paired per seed) | 95% CI includes 0, or the mean gap is < 15% of the greedy score | Information handling doesn't pay. Raise price volatility or staleness, or the size of gluts |
| B2 | Greedy − random | Random ≥ 0.5 × greedy | The economy is too forgiving. Raise wages and spreads |
| B3 | Do-nothing agent | Ends with net worth ≥ its start | There is an idle exploit. Wages must drain about 1% per 10 days |
| B4 | **Loop-bot** (finds the best route in days 1–10, then repeats it forever) | Within 10% of the planner | A dominant loop exists. The §2 replacement for reactive rivals failed, so raise seasonal drift or depth impact |
| B5 | Paired effect size of planner versus greedy | Cohen's d < 0.8 | Seed variance is too large relative to skill. Lower the event shock sizes |
| B6 | Flip rate (R2's test: oracle's best action changes between observe and commit) | < 15% of decisions | Information mechanics are decoration |
| B7 | **Per-mechanic ablation**: freeze the mechanic (no wind change, ages hidden, no storms, no depth) and re-run the planner | Planner score changes < 5% **and** greedy–planner gap changes < 5% | That mechanic earns nothing, so cut it before v1. This is how the "must-have" list gets *proven* instead of argued |
| B8 | Sinking rate | Planner > 3%, or greedy < 5% | Risk is either a lottery or absent |
| B9 | Oracle (full information) − planner | < 10% | The game is nearly solved by the heuristic, so it has no headroom left to rank LLMs |

I expect the hand-written planner to land around **1.4–1.8× greedy**, not 3×. A gap that size is enough if B5 holds.

---

## 6. Critique of R2 and R3

### R2 (methodology): strong, and I adopt most of it, but I disagree on two points
**Adopted:** keyed counter-based RNG, the flip-rate test, per-seed normalization against random and greedy, the notes field
capped at about 400–500 tokens, `legal_actions` in the observation, and the separate `harness_failure` bucket.

**Disagreement 1: Mode B (thinking-cost clock) should not be the headline.**
- At strategic scale it barely bites. With K = 400 tokens per game-hour, 8k reasoning tokens costs 20 hours, which is under 1 day on a
  3.5-day leg. It only matters in chases, and we have just agreed to auto-resolve encounters in one roll. So Mode B
  adds measurement complexity (tokenizer normalization, hidden reasoning tokens, a published K) to a game where it
  changes few outcomes.
- It mixes two axes. A model that reasons well but at length loses points for verbosity, not for bad decisions. That
  is a real deployment property, but it belongs in a separate column.
- Providers that hide their reasoning-token counts would have to run in a different configuration, which makes the headline
  comparison unequal on exactly the models people care about.
- **Proposal:** the headline is Mode A (world frozen while the model decides; actions cost their game time; interrupts
  during multi-day actions; R2's stale quotes plus `min_price` limits still apply). Mode B is a reported secondary track.
  The "real-time" requirement is met by the world moving *during actions* and by interrupts, which every
  model faces identically.

**Disagreement 2: reactive rivals** (see §2). Determinism is not the same as common random numbers.

**Smaller points:**
- `xy` coordinates and `dist_nm` in the observation add spatial detail that a graph does not need. Use the edge plus days-remaining.
- 12–15 verbs is more than needed after the cuts. 8 is enough (§7).
- "Retire" as an action creates a stop-early option that interacts with normalization. Drop it, since the fixed horizon already handles stopping.

### R3 (feasibility): right about scope, and I accept the cuts, but three points need correcting
**Adopted:** the 25% single-roll cap, forced liquidation at fixed reference prices, batched port actions (≤4 sub-actions),
the 3 ship classes, the out-of-scope list (morale, nations, fleets, tactical combat), and the realistic LOC accounting.

**Correction 1: 15–20 event types is too many for v1.** Each type is a balancing surface. Five types, each tied to a
distinct decision (§1), give the same re-planning test. Add more only if ablation B7 shows events carry the
planner–greedy gap.

**Correction 2: the 120-day horizon kills the upgrade decision** (§3). R3's own scope keeps 3 ship classes, and that
investment needs at least two payback windows to be a real choice.

**Correction 3: reference-price liquidation needs a haircut.** If final cargo is valued at the per-seed mean
base price, an agent can buy cheap goods on day 179 and score the spread with no sale risk. Use **0.7 × the per-seed mean
base price**, which makes end-game hoarding strictly worse than selling.

**On R3's Q3 (expected gap):** see §5. My target is planner ≈ 1.4–1.8× greedy, and B1/B5 decide whether the design ships.

---

## 7. Revised recommendation: "Trade Winds v1" (Pirates-lite merchant captain)

| Item | Value |
|---|---|
| Map | 12 procedural ports, Delaunay graph pruned to degree 2–4, edges of 1–6 days, 4 storm zones |
| Goods | 6. Each port produces 2 and demands 2. Base prices ±30% per seed, plus seasonal drift of ±25% on a 90-day cycle |
| Horizon | 180 days, about 80–100 decisions |
| Clock | Simulated. The world is frozen while the model decides (headline). Actions cost days. Interrupts fire mid-voyage |
| Random movers (all exogenous and keyed) | Global wind (shifts every 12h), zone storms plus a 2-day forecast that is 60–70% accurate, OU price noise, 3 rivals on pre-generated itineraries, 3 patrols, 5 event types at about 1 per 12 days |
| Endogenous (deterministic) | Player price impact (1.5% per 10 units, half-life 5d), encounter rolls keyed by `(seed, tick, encounter_id, choice)` |
| Ship | 3 classes (sloop 60 cargo, brig 100, galleon 160; wages 20/35/55 g/day; upgrade cost 3,000g / 7,000g), hull 0–100 |
| Actions (8) | `sail(port)`, `trade([{buy/sell, good, qty, limit}] ≤4)`, `buy_info(port, tier)`, `repair(amount)`, `upgrade(class)`, `wait(days)`, `respond(fight/flee/pay)`, `notes(text)` (free, ≤400 tokens) |
| Encounters | Shown p_win and p_flee plus the pay-off cost. One roll. Loss capped at 25% of net worth. Defensive only |
| Score | Forced liquidation at 0.7 × the reference price. Sinking ends the episode with gold only. Normalized per seed: 0 = random, 1 = greedy. Report IQM with bootstrap CIs |
| Release gate | Baseline checks B1–B9 pass on 40 seeds before any model runs |
| Size | About 3.6k LOC, about 10 dev-days plus 5 days of balancing |

**The one point I'd still fight for:** the headline must be Mode A (frozen world), not Mode B. A game about multi-day voyages
should measure whether the model *uses* changing information, not how many tokens it spends doing so.
