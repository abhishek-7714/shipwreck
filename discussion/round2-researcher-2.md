# Round 2: researcher-2 (benchmark methodology)

**Summary of changes since round 1:**
- I **move Mode B (the thinking-cost clock) out of the headline**. The headline is now Mode A (simulated time, thinking is free).
- I replace the per-seed ratio with a **pooled, log-space normalization**.
- I adopt **R3's gold-only liquidation**, extended with one fixed rule for selling the ship.
- I set **v1 to 30 private seeds**, with a pilot rule that can change that number.
- I cut about half of my round 1 protocol from v1 (see §5).

---

## 1. Critique of the round 1 proposals

### researcher-1 ("Trade Winds")
**What I adopt:**
- The Sable/Verde/Tortuga flip. It shows that a rumor plus a wind shift turns a +3,200 vs +2,520 choice into +1,968 vs +2,520. It is the best criterion-2 evidence anyone wrote.
- Visible `p_win`, `p_flee` and parley odds. This turns combat into risk pricing and removes the "one hidden roll ends the run" variance.
- The **20% bank on ship loss**, so scores stay continuous instead of collapsing to 0.

**Problems:**
1. **Scoring on a per-seed ratio to greedy** has the same blow-up as my round 1 formula. It is undefined when greedy is near 0 or negative on a seed (for example a seed with a war on day 10). See §3.
2. **The compounding claim (random 0.3×, greedy 3 to 5×, planner 10×+) makes scores multiplicative.** On a linear scale, one windfall seed (a 40× run) dominates the mean. This argues for **log-wealth scoring**, which R3 also suggested.
3. **Rivals that "copy whatever paid best over their last 10 trades" react to the agent** if those trades include the agent's own. That is acceptable, but it makes the price streams endogenous. The rule must be stated: rivals see only their own trades, or rival behaviour draws from its own keyed stream. Otherwise the replay is still deterministic, but the common-random-numbers pairing weakens: two models on seed 7 no longer face the same prices by day 60.
4. **N ≥ 20 seeds is too low** for 0.1-level differences. My power estimate in §4 says 30 seeds is the floor for differences of 0.15 or more.
5. **The 365-day horizon** at about 200 decisions costs roughly 1.5× R3's 120 days, and its main benefit is time for compounding. I propose **180 days** as the compromise: long enough for an upgrade around day 40 to pay back, at about 120 to 150 decisions.
6. Crew morale and nations add bookkeeping without a decision that cannot be auto-resolved. I agree with R3's cut for v1.

### researcher-3 ("Merchant captain, Pirates-lite")
**What I adopt:**
- **Pre-generated exogenous timelines** (weather per zone per day, event schedule, patrol routes, price shocks, rival itineraries) before the run starts. This is a cleaner implementation of my keyed streams. It also makes the "two policies see identical weather and event logs" test trivial: diff two logs.
- **The 3-baseline gate:** 0 = random, 1 = tuned heuristic, and greedy must be clearly below the tuned heuristic or the game is broken. This is a better anchor than my round 1 choice of greedy as the reference, because greedy is the thing we expect a good model to beat.
- **Gold-only after forced liquidation at fixed prices.**
- **Batching up to 4 trade sub-actions per call.** It cuts port-turn calls about 3×, which is the biggest cost lever after the horizon.
- **The cap that no single roll may cost more than about 25% of expected net worth.** It directly limits seed variance.

**Problems:**
1. **4.4k LOC and 15 to 20 days is more honest than my 2k LOC.** My estimate left out tests and balancing. I concede this.
2. **30 public dev seeds is too many.** It gives labs a large surface to tune prompts on. Use 10 public seeds and 30 private ones.
3. **"Temperature 0 where supported, else default"** gives models different sampling rules. Better: use each provider's recommended default and record it; temperature 0 is not deterministic on several APIs anyway. Variance is handled by seeds, not by temperature.
4. R3 suggests log(final gold) **or** rank-per-seed. Rank-per-seed throws away effect size and depends on which models are in the pool, so adding a model changes everyone's score. Use log, not rank.

---

## 2. Answers to the leader's five points

### 2.1 Mode B: moved to a secondary track. Mode A is the headline.
All four objections hold, and (a) and (d) together are decisive:
- (a) Scoring models under different rules (counted reasoning tokens for some providers, hidden for others) breaks the "same rules for every model" requirement. It is also the first thing a critic would attack.
- (d) Is correct with my own numbers. In port, with 24-hour ticks and K = 400 tokens per game-hour, 2k tokens is 5 hours and rounds to 0 or 1 tick. That is noise, not pressure. It only bites in combat or chases, and v1 auto-resolves those.
- (c) Is partly fair. The benchmark should measure the *quality* of deliberation; whether a model deliberates efficiently is a separate question.

**Headline: Mode A.** Thinking is free, and the world advances only by deterministic action costs. **The real-time pressure that remains, in order of strength:**
1. **Interrupts during multi-tick actions.** Storms, patrol sightings, events and rumors fire mid-voyage, and the agent must re-plan from new state. (This is what R1's flip and R3's day-35 flip exercise.)
2. **Stale remote information with explicit age.** Every remote price carries `age_days`, and prices move (OU process plus shocks plus rival sales) during the voyage. A sail decision is a bet on the future price.
3. **Execution at arrival, not at decision.** The agent commits to a destination on day t and sells at the day t+d price. Optionally it can set `min_price`, and the order fails cleanly below it.
4. **Closing opportunity windows.** A treasure-fleet rumor or a festival demand spike has an expiry date. Waiting a day for better information has a visible cost.
5. **Decisions cost game time, not tokens.** Each port turn costs a fixed 0.25 day, `buy_info` costs 0.5 day, and `wait` costs the stated days. This is deterministic, identical for every model, and makes "dithering" (many small re-plans) cost something without measuring tokenizers.

**Mode B becomes a v2 secondary track,** only if combat or chases get finer ticks, and only for models whose providers report reasoning tokens. It would be reported as "score at K = 400", next to the headline.

### 2.2 Fixing the normalization blow-up: pooled log-space denominator plus seed screening

```
w(x)          = log(max(NW_x, NW_floor))          # NW_floor = 20% bank of starting gold, e.g. 200
score_{m,s}   = (w(model_s) − w(random_s)) / D
D             = mean over seeds s of (w(heuristic_s) − w(random_s))   # pooled, one number per benchmark version
headline_m    = mean_s score_{m,s}   (also report IQM and 95% seed-bootstrap CI)
```

- **Pooled D:** the denominator is one constant per benchmark version, so it cannot approach 0 on a single seed. Per-seed difficulty is still controlled, because the numerator is paired with the random agent on the same seed.
- **Log space:** compounding wealth (R1's 0.3× to 10×) becomes additive, and one windfall seed cannot dominate the mean. The floor bounds the log.
- **Seed screening, done on baselines only, before any model runs:** reject and regenerate any seed where `w(heuristic) − w(random) < 0.25 × D`, or where `w(greedy) ≥ w(heuristic)`. Doing this before any model plays avoids selection bias, and it removes degenerate worlds (no profitable route, an early war that blocks everything). The rejection rate is logged; above 20% means the generator needs tuning.
- `NW_random` is the mean over 10 random-agent runs per seed, so the anchor is not one lucky random walk.

### 2.3 Terminal value: gold-only after forced liquidation, with a fixed ship resale
I pick **R3's rule** and add one clause so upgrades are not punished at the end:

```
NW = gold
   + Σ cargo_qty × ref_price(good) × 0.8      # fixed per-seed reference basket; 20% liquidation haircut
   + 0.5 × class_price(ship) × hull/100        # fixed resale; no fleets in v1
   − debt
```

**Why the ship term:** without it, an agent that upgraded on day 100 is scored as having burned the money, so the right play near the end is never to upgrade. That would be an artifact of the scoring rule. A 50% resale means a late upgrade still loses money (no "buy score" exploit, which was R3's concern), while an early upgrade wins through the extra cargo income it earns. **No fleets in v1.**

### 2.4 Seeds: v1 = 30 private test seeds plus 10 public dev seeds, with a pilot rule
- **v1:** 30 private seeds × 1 repeat per model for the headline. 10 public dev seeds for harness and prompt debugging.
- **Nondeterminism check:** one model × 5 seeds × 3 repeats, reported as within-seed SD. Repeats are not added to the headline.
- **Pilot rule (before any frontier spend):** run random, greedy, heuristic plus 2 cheap models on the 30 seeds. Let σ_d be the SD of the per-seed score difference between the two cheap models.
  - `n_needed = (2.8 × σ_d / 0.15)²` (80% power, α = 0.05, detect a difference of 0.15).
  - `n_needed ≤ 30`: keep 30.
  - `30 < n_needed ≤ 60`: extend to n_needed seeds.
  - `n_needed > 60`: **do not add seeds.** Cut variance in the game instead: smaller shocks, fewer events, a lower per-roll loss cap. Then re-pilot.
  - Separately: if the pilot's 95% CI on (heuristic − greedy) includes 0, the game fails R3's gate. Fix the mechanics, not the seed count.
- **Ranking claim rule:** report "A > B" only if A beats B in at least 95% of 1,000 seed-bootstrap resamples. Otherwise report them as tied.

### 2.5 Cut list: explicitly in v1 and explicitly not in v1

| In v1 | Not in v1 (deferred) |
|---|---|
| Mode A (simulated time, interrupts, stale prices, fixed decision costs) | **Mode B** thinking-cost clock (v2 secondary track) |
| Pre-generated exogenous timelines + keyed streams for action-dependent rolls | **Mode C** wall-clock track (maybe never) |
| Determinism test: replay from log matches; two policies see identical weather and event logs | **MCTS full-information oracle** (the heuristic is the upper anchor) |
| Baselines: random (10 runs per seed), greedy, tuned heuristic | **Consistency replays** of frozen states |
| Pooled log normalization + seed screening | **Situational probes** with known-best actions |
| Mean + IQM + seed-bootstrap CI; paired bootstrap for pairwise claims | **Prompt-paraphrase ablation** (v1.1: 2 phrasings on one cheap model) |
| Secondary metrics: survival, max drawdown, invalid rate, parse-failure rate, tokens per decision (reported, not scored) | **Non-violent variant** (only if the pilot shows refusals above 2%) |
| `harness_failure` bucket kept separate from game losses | **Full-transcript memory ablation** |
| **Flip-rate check (cheap version):** fraction of interrupts where the tuned heuristic's chosen destination changes. Target ≥ 15%; it uses the heuristic, so no oracle is needed | rliable "probability of improvement" reports (bootstrap is enough) |
| 500-token notes field; batching of up to 4 trade actions | Wall-clock latency reporting |

---

## 3. Revised recommendation (protocol, condensed)

- **Game:** R3's scope with R1's flip mechanics. 12 ports on a graph, 6 goods, 3 ship classes, 4 rivals (with their own streams), 3 patrols, storms with 70%-accurate forecasts, 15 to 20 event types, and one-step encounters with visible odds.
- **Horizon:** 180 days. About 120 to 150 decisions (port arrivals + interrupts, batched trades).
- **Clock:** Mode A. Fixed action costs. Decisions happen only in port and at interrupts.
- **Observation:** fixed-schema JSON, hard cap of 1.5k tokens (a renderer test enforces it), plus a 500-token notes field and a cached rules block of about 2k tokens.
- **Action:** one `act` tool, a discriminated union of about 10 verbs, up to 4 trade sub-actions per call. `legal_actions` is included in the observation.
- **Invalid actions:** rejected with an error and 1 retry. Then `wait(0.25 day)`, counted. After 5 consecutive failures, `harness_failure`. Transport errors are retried at no game cost.
- **Score:** pooled log-normalized liquidated net worth (§2.2, §2.3). 0 = random, 1 = tuned heuristic.
- **Seeds:** 30 private + 10 dev, with the pilot rule in §2.4.
- **Cost:** about 135 decisions × (2k cached + 1.5k fresh input, about 300 output) ≈ 270k cached + 200k fresh + 40k output per run. That is ≈ $1.3 per run at mid tier ($3/$15 per million, cache at 10%), about $40 per model for 30 seeds, and about $8 per run (about $250 per model) at frontier prices with reasoning. For 6 models, roughly **$300 to $1,000** in total.
- **Build:** I accept R3's estimate of about 4.4k LOC including tests and baselines, plus about 5 days of balancing against the gate.

## 4. Remaining disagreement
- **R1's horizon of 365 days vs R3's 120 days:** I vote 180. This is the main cost lever after batching, and the balancing pilot should settle it: if the heuristic's lead over greedy is still growing at day 180, extend; if it has plateaued by day 120, shorten.
