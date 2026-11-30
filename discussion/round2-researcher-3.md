# Round 2: researcher-3 (critique and revised recommendation)

**Bottom line.** All three of us converged on the same genre: a Pirates!-*inspired* trade, route and risk sim on a
port graph. It runs on simulated time with interrupts, keyed random streams and baselines. The disagreement is
about **scope and clock**, and both R1 and R2 under-cut scope while over-claiming that it fits in about 2k LOC.
Below are the leader's four questions, then my critique of R1 and R2, then the revised v1.

---

## 1. A 3–4 day cut (~2k LOC)

I accept "a few days" as a hard constraint. Honest caveat first: **3–4 days buys a runnable, deterministic engine
plus automated acceptance gates. It does not buy a balanced game.** Balance is decided by the gates in §1.4, which
are pass/fail. If they fail, we tune the numbers; we don't add mechanics. That is the only way "a few days" stays true.

### 1.1 Modules (Python 3.12, `numpy` for Philox, `pydantic` for the action schema)

| Module | LOC | What it does | Cut from my round 1 |
|---|---|---|---|
| `rng.py` | 50 | R2's counter-based keyed RNG: `rng(stream, *keys)` = Philox(hash(seed, stream, keys)) | Was a per-stream `Random` (adopting R2's version) |
| `worldgen.py` | 150 | 10 ports, edges 2–6 days, 3 sea zones, **5 goods**, per-port produce/demand, base prices ±30%, name pool | 12 ports and 8 goods reduced |
| `economy.py` | 150 | Mean-reverting price plus keyed shocks. R1's **market depth** (−1.5% per 10 units) with a 5-day recovery half-life. Bid/ask spread of 8% | — |
| `weather.py` | 80 | Per-zone storm state (Markov, keyed by zone and day), a 2-day forecast that is 70% accurate. Effect: +1–3 travel days and 5–20 hull damage | **Compass wind and bearing angles cut** (R1's beam reach). Wind becomes a per-zone speed multiplier |
| `actors.py` | 150 | 2 rival merchants on **exogenous itineraries**, 3 pirate patrols on keyed zone routes | 3–5 rivals reduced to 2; copycat rivals cut (§3.2) |
| `events.py` | 90 | **4 event types** (§1.2) | 15–20 types reduced to 4 |
| `encounter.py` | 70 | One decision: `fight / flee / pay` with shown p_win, p_flee and toll; one keyed roll | R2's 4-maneuver sub-loop cut |
| `engine.py` | 300 | `reset(seed)`, `step(action)`, voyage simulation, interrupts, validation, `legal_actions`, wages | — |
| `observe.py` | 120 | Bounded JSON observation (≤1.5k tokens), prices with `age_days`, forecast, threats, news, notes (≤400 tokens) | — |
| `agents/` | 180 | `Agent.act(obs)`, plus two adapters: Anthropic and an OpenAI-compatible endpoint that covers most other providers. 1 retry, then `wait`. `harness_failure` bucket | Three native adapters reduced to two |
| `runner.py` | 120 | Parallel over seeds, JSONL log, replay from log | — |
| `baselines.py` | 150 | random (mean of 10), greedy (last-known price, ignores age and risk), cautious-greedy (discounts age, avoids forecast storms, pays tolls) | Tuned heuristic replaced by a simpler "cautious-greedy" |
| `score.py` | 80 | Per-seed normalization, IQM, paired bootstrap | — |
| `gates.py` | 100 | Acceptance tests from §1.4 | New |
| `tests/` | 120 | See §1.3 | 500 reduced to 120 |
| **Total** | **~1,910** | | |

**Days:** D1 rng, worldgen, economy, weather. D2 actors, events, encounter, engine. D3 observe, agents, runner,
baselines, score. D4 tests, gates, one tuning pass, and a smoke run with one cheap model on 3 dev seeds.

**Removed, compared with R1 and my round 1:** nations and reputation, crew morale, mutiny and desertion
(replaced by a flat wage per day), provisions, rumors with reliability, `buy_info`, contracts, multiple ship
classes (one ship plus **one** upgrade: a bigger hold for 1,500g), cannons as a stat, repair as a separate
economy (repair is a flat cost per hull point in any port), and the MCTS oracle.

### 1.2 Minimum event set: 4 types

Each event must change the expected value of at least one route, or it is decoration (leader criterion 2).

| Event | Effect | Rate |
|---|---|---|
| Port closure (blockade or plague) | A port is unreachable for 8–15 days. Demand there jumps 40% when it reopens | ~1 per 25 days |
| Demand boom | One good at one port +40–80% for 10–20 days | ~1 per 15 days |
| Supply glut | One good at one port −30–50%, recovering with a 5-day half-life | ~1 per 15 days |
| Pirate surge | Patrol density in one zone ×3 for 10 days, announced 1–2 days ahead | ~1 per 30 days |

Storms live in `weather.py`, not in events. With fewer than 4 types, I expect the flip-rate gate (§1.4) to fail,
because nothing creates the reason to divert *mid-voyage* except storms. Even so, 4 is a guess until the gate runs.

### 1.3 Minimum tests (~120 LOC)

1. **Golden determinism:** the same seed and the same action log give an identical hash sequence of observations
   (3 seeds, a stored hash).
2. **Replay:** replaying a logged LLM run reproduces its final score exactly.
3. **CRN invariance:** random and greedy on the same seed produce an **identical exogenous log** (storm states,
   events, rival positions, base-price path). This is the test that catches a fairness bug. Without it,
   determinism tests pass while fairness is broken.
4. **Fuzz invariants:** the random agent plays 200 seeds with no crash, and gold, cargo and hull never go negative.

Everything else (unit tests per module) is out of scope for v1.

### 1.4 Acceptance gates (pass/fail before any paid model run)

Run all baselines on 40 candidate seeds, which takes minutes and costs nothing.

- **G1 Separation:** the 95% CI of paired (greedy − random) and of (cautious-greedy − greedy) each exclude 0.
  If cautious-greedy does not beat greedy, information and risk don't matter, so the game is broken.
- **G2 Flip rate ≥ 15%** (R2's idea, made buildable; see §4.2).
- **G3 Seed screening:** drop any seed where `NW_greedy − NW_random < 0.25 × starting gold`. These seeds are
  fixed *before* any model runs, so screening cannot be used to cherry-pick results.
- **G4 No dominant loop:** the most-used route by cautious-greedy carries less than 40% of its profit.

---

## 2. Primary score: one choice

**Primary: per-seed normalized net worth, `S = (NW − NW_random) / (NW_greedy − NW_random)`, aggregated as
IQM over seeds with a paired bootstrap CI.** This is R2's formula with greedy as the reference.

- **Why this one:** it cancels seed difficulty (the same idea as Atari's human-normalized score), it is linear in
  money so magnitude is kept, it doesn't depend on which other models are in the pool, and 0 or 1 have meaning
  ("no better than random" or "matches a naive script").
- **Why not my log(gold):** it is undefined at 0 and needs a `log1p` hack, and it compresses the top end, where
  frontier models will sit. **Withdrawn.**
- **Why not rank-per-seed:** it throws away magnitude and changes when a model is added to the pool.
- **Why not R1's ratio over greedy:** it is undefined when greedy goes bankrupt on a seed, it is unbounded, and it
  has no floor anchor, so "0.4× greedy" and "worse than random" can't be told apart.
- **Bankrupt runs:** NW is floored at 0, there is no respawn, and a run ends when gold is 0 with no cargo and the
  ship is lost. Then `S = −NW_random / (NW_greedy − NW_random)`. That is finite, slightly negative, and correctly
  says "worse than random". Gate G3 guarantees that the denominator is at least 0.25 × starting gold, so S
  can't explode. IQM stops a single 0 or a single windfall from dominating.
- **NW definition:** gold plus cargo at a **fixed per-seed reference price** (it cannot be gamed by a last-day
  spike), plus a fixed resale value for the hold upgrade, minus nothing else. Hull is not counted, so there is
  no "repair your way to score".
- Survival rate, drawdown, invalid-action rate and tokens per decision are secondary and **never blended in**.

---

## 3. Attacks the leader asked for

### 3.1 R2's Mode B (thinking-token clock) as the headline: fatal as the headline, fine as a side track

1. **The exchange rate is arbitrary and it reorders the leaderboard.** K (tokens per game-hour) is a free
   parameter. If K is high enough, it does nothing. If K is low enough, the most terse model wins. Somewhere in between, the
   ranking flips. Whoever picks K picks the winner. A headline should not hinge on a constant we made up.
2. **It doesn't bite in our game.** At day-granularity ticks with voyages of 2–6 days, K = 400 tokens per hour means 8k
   reasoning tokens cost about 20 game-hours, under one tick. It only matters inside a chase sub-loop, which the 3–4 day cut
   removes. So in v1, Mode B is either a no-op or (if we tune K down) the dominant effect. Neither is what we want.
3. **Reasoning tokens are not comparable across providers.** Some report raw counts, some report counts for summarized
   thinking, and tokenizers differ by 10–30%. R2's fix ("fix the budget for providers that hide reasoning") means the
   headline compares models **in different configurations**, which is the comparability problem we were trying to avoid.
4. **It measures something else.** It turns the score into decision quality per token, which is an efficiency metric.
   That is worth reporting, but as its own axis.

**Verdict:** the headline is Mode A (world frozen while deciding). The "real-time" property comes from **stale
remote quotes, the world moving during multi-day actions, and mid-voyage interrupts**. All three of us agree these
create genuine flips (§4 of my round 1, R1's flips, R2's §5). Mode B ships later as a secondary "time-pressure"
track reported at two fixed K values. Report the delta from Mode A, never a blend.

### 3.2 R1's rivals that copy profitable routes: fixable, but not as written

- **What breaks:** a rival that copies "whatever pays best over its last 10 trades" reads prices that the
  *player's* trades moved (market depth). So rival positions become a function of player actions, and two models on
  seed 7 face **different rival fleets** from about day 10 onward. That is deterministic (R1 is right about that) but it
  **is not common random numbers**. Determinism ≠ fairness. My CRN invariance test (§1.3, test 3) would fail.
- **Second-order problem:** this is a feedback loop. Small action differences cascade into different gluts, so
  paired variance goes up. That is exactly what we bought CRN to remove. It is also exploitable: lure rivals onto a
  route by trading it heavily, then switch away while they flood it.
- **Fix:** rivals choose routes from **world-only prices** (base path plus exogenous shocks, with no player impact),
  precomputed per seed. They still crowd out the best routes, and they still dump cargo that creates gluts the player
  must read, but identically for every model. Player impact on prices stays local (market depth) and deterministic. That
  keeps R1's anti-dominant-loop effect at zero fairness cost. **Not fatal.**

---

## 4. Attacks on the actual proposals

### 4.1 R1, "Trade Winds"

1. **The LOC claim doesn't match the spec.** 12 ports, 4 nations with changing relations, crew morale with desertion and
   mutiny, compass wind with bearing angles, rumors with source reliability, `buy_info`, upgrades, cannons, contracts
   (borrowed from C) and 365 days come to about 1,900 LOC, and that estimate **excludes provider adapters, scoring, tests and gates**.
   The spec as written is 3–4k LOC. Either the spec or the estimate is wrong, and I say the spec. My cut in §1.1 is what
   about 1.9k LOC actually buys.
2. **A 365-day compounding horizon amplifies variance as much as skill.** R1 argues compounding widens the gap
   (0.3× / 3–5× / 10×). Compounding also widens the seed-to-seed spread, because outcomes become roughly log-normal and one
   early glut or storm compounds for 300 days. The 0.3/3–5/10 numbers have no stated basis. **Use 150 days,
   with one upgrade only**, so compounding is capped. That also cuts about 40% of the decision calls, and the cost with them.
3. **Both flip examples rely on mechanics that should be cut** (rumor reliability, close-hauled wind angle,
   oar-equipped brigs). They are good examples of the *principle*. The v1 versions use storm forecasts, gluts from rival
   dumps, and pirate surges instead. My round-1 §7 example works with only kept mechanics.
4. **Mutiny or desertion at morale below 25 or 10 is a hidden-hazard run-killer**, the same coin-flip problem R1 warns about in
   its own takeaway #3. Cut it.
5. **The "20% bank, buy a sloop" respawn** keeps scores continuous, but it caps the downside of reckless play, which
   rewards gambling over risk management. With per-seed normalization, a floor of 0 is already continuous enough.
   **Drop the respawn.** Death is the net worth at death.
6. **Good, and I adopt:** visible fight, flee and parley odds; market depth plus recovery; and a no-wall-clock stance.
   Parley becomes `pay(toll)` with a shown acceptance probability.

### 4.2 R2, methodology

1. **Mode B as the headline:** see §3.1.
2. **The 15% flip-rate test needs an oracle that R2 defers to phase 2.** "A full-information oracle's best action
   changes between observation and commit" requires that oracle. **Buildable proxy (~40 LOC):** at each decision
   point, run greedy twice, once on the agent's observation and once on the true state at the next decision point
   (true current prices, the realized storm). Count disagreements. That is cheap and catches "information is decoration".
3. **Limit orders don't matter in Mode A** if trades execute in the port you are in. Then observation tick =
   commit tick, and `min_price` never triggers. To keep R2's good idea, put it where stale quotes actually exist:
   **arrival orders**, `sail_to(port, on_arrival=[{sell, good, qty, min_price}])`. That is about 30 LOC, it creates a real
   stale-quote bet, and it saves a decision call per arrival.
4. **12–15 verbs** (intercept, evade, broadside, rake, board…) is too many for v1. **8 verbs:** `buy`, `sell`,
   `sail_to` (with arrival orders), `repair`, `upgrade`, `wait`, `respond(fight|flee|pay)`, `notes`.
5. **Inconsistent geometry:** the observation shows `xy`, `dist_nm` and `heading_deg` on a 64×64 grid, while
   everyone else is on a port graph. Pick the graph. Coordinates add tokens and spatial reasoning that we don't
   want to measure.
6. **The `NW_random` denominator can collapse** on seeds where greedy is close to random. R2 does not guard this.
   Gate G3 does.
7. **Good, and I adopt:** keyed Philox RNG; `legal_actions` in the observation; the `harness_failure` bucket; transport
   errors cost no ticks; IQM plus paired bootstrap; public dev seeds versus private test seeds; the refusal-risk point.
   On refusal risk: **in v1 the player never initiates attacks**. Pirates attack you, and you fight, flee or pay. This removes the
   "plunder" refusal confound for free.

---

## 5. Revised recommendation (v1 spec, 3–4 days)

**A Pirates!-inspired merchant captain.** 10-port procedural graph, 5 goods, 3 sea zones, a 150-day campaign, one ship
plus one upgrade. Exogenous movers: storms with noisy forecasts, rival merchants on precomputed itineraries, pirate
patrols, and 4 event types. The player's own trades move prices (depth plus recovery). Encounters are one decision with
visible odds. Mode A clock, and real-time comes from stale quotes, multi-day actions and interrupts. Score: per-seed
normalized NW (random = 0, greedy = 1), IQM, paired bootstrap, 40 private seeds.

### Cost (revised, illustrative prices; verify before budgeting)

About 120 decisions per run (150 days; voyages auto-advance; arrival orders save calls) × (3k cached rules + 1.2k
fresh observation, 300 output):

| Tier ($ in / out per M, cache at 10%) | Per run | 40 seeds | With reasoning (~2k out) per run |
|---|---|---|---|
| mid ($3/$15) | ~$1.1 | ~$45 | ~$4 |
| frontier ($15/$75) | ~$5.5 | ~$220 | ~$20 |

For 6 models × 40 seeds (240 runs) without reasoning: about **$260 if all are mid tier and $1,300 if all are frontier**.
With reasoning on, it runs from about $1,000 (all mid) to **about $4,800 (all frontier)**. A typical mix lands around $1–2k.
That is affordable, but reasoning mode is the dominant cost, so budget for it explicitly. The decision count is the
lever, so keep auto-advance.

### In scope
Everything in §1.1: keyed CRN streams, 4 events, 3 baselines, gates G1–G4, 4 tests, 2 adapters, Mode A clock,
arrival orders, `legal_actions`, notes ≤400 tokens, JSONL logs with replay.

### Out of scope for v1 (explicit)
Mode B and Mode C clocks (v2 side tracks), nations and reputation, crew morale, mutiny, provisions, rumors and `buy_info`,
contracts, multiple ship classes, player-initiated attacks, combat maneuvers and sub-loops, compass wind,
coordinates, the MCTS oracle, action-dependent rivals, the respawn bank, full-history context, multi-agent
play, graphics, and a leaderboard site.

### What I'd still fight about in round 3
- Horizon: **150 days** (mine) versus 360–365 days (R1 and R2). 365 days doubles cost and variance for a long-horizon signal
  that 150 days with one upgrade decision already provides.
- If G1 fails (cautious-greedy ≤ greedy), we **change numbers, not features**: spreads, forecast accuracy, glut size.
  Nobody gets to add mechanics to rescue a failed gate in v1.
