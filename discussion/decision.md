# Decision: "Trade Winds v1", a Pirates!-inspired merchant-captain benchmark

Status: final for Phase 1. Inputs: round1-3 files from researcher-1 (R1), researcher-2 (R2), researcher-3 (R3).
All numbers marked *(tune)* are starting values. The acceptance gates in §4 decide the final values. If a gate
fails, we change numbers, never add mechanics.

---

## 1. The game

The model is a merchant captain with one ship, trading 5 goods across 10 procedurally generated ports for 150
in-game days. Prices drift and shock. Rival merchants dump cargo and cause gluts. Per-zone wind and storms change
voyage times and damage the hull. Pirate patrols create route risk. Four event types (port closure, demand boom,
supply glut, pirate surge) break plans mid-voyage. The model only ever sees remote prices as **stale quotes with an
age**, so every voyage is a bet on future prices made from old data, and the world keeps moving during the 2-6 days
the ship is at sea. Mid-voyage interrupts force re-planning on new information. Combat is not a minigame. When a
pirate attacks, the model chooses fight, flee or pay with **visible odds**, resolved in one seeded roll. The score is
final net worth (gold after forced sale of cargo at fixed reference prices), normalized per seed so that a random agent
scores 0 and a scripted greedy trader scores 1. It is inspired by the *Pirates!* genre but uses no names, maps,
numbers or mechanics from that game.

## 2. Core loop, observation and action

### Clock (headline = "Mode A")
- Simulated time. **The world is frozen while the model decides.** Each action costs game time (trading in port
  0.5 day, voyage = edge days × zone wind multiplier, `buy_info` 0.5 day, `wait(n)` n days).
- The model is called only at **decision points**:
  1. arrival in a port, or idle in port;
  2. **interrupts during a voyage**: storm forecast changes on the current route, a pirate patrol is sighted, an
     event fires that affects the destination or route (closure, glut, boom, pirate surge);
  3. an encounter (pirate attack).
- Between decision points the engine advances days with no API calls.
- "Real-time" comes from three things every model faces identically: stale remote quotes, a world that moves during
  multi-day actions, and interrupts. Wall-clock time and token-cost clocks are **not** in the headline score (see §5).

### Turn protocol
```
obs = env.reset(seed)
while not obs.done:
    action = agent.act(obs)          # one API call, one tool call
    obs = env.step(action)
```
The model gets a static rules prompt once (~2.5k tokens, prompt-cached) and a fresh observation each call
(~1.2k tokens, hard cap 1.5k). There is no conversation history. The model has a `notes` field it can rewrite (≤400
tokens) that persists between calls. It is the only memory.

### Observation (JSON, bounded)
```json
{
  "day": 63, "days_left": 87,
  "gold": 2410, "ship": {"hull": 72, "hold_used": 40, "hold_max": 100, "upgraded": true, "wage_per_day": 30},
  "cargo": {"spice": {"qty": 40, "avg_cost": 22}},
  "location": {"at_port": null, "voyage": {"from": "Kessra", "to": "Ombar", "zone": "Z2", "days_remaining": 3.5}},
  "here_prices": null,
  "known_prices": {
    "Ombar":  {"spice": {"bid": 58, "ask": 63, "age_days": 8}, "cloth": {"bid": 31, "ask": 34, "age_days": 8}},
    "Vesh":   {"spice": {"bid": 44, "ask": 48, "age_days": 3}}
  },
  "routes_from_here": [{"to": "Vesh", "zone": "Z1", "base_days": 2}, {"to": "Ombar", "zone": "Z2", "base_days": 3.5}],
  "weather": {"Z1": {"now": "fair", "forecast_2d": "fair"}, "Z2": {"now": "strong", "forecast_2d": "storm 60%"}},
  "threats": [{"zone": "Z2", "kind": "pirate_patrol", "seen_day": 62}],
  "news": ["d62 rival merchant docked at Ombar with spice", "d60 Port Tal closed until ~d72"],
  "interrupt": {"reason": "forecast_changed", "detail": "Z2 storm risk 15% -> 60% for d64-66"},
  "last_action_result": {"ok": true, "msg": "Departed Kessra for Ombar"},
  "legal_actions": ["divert", "continue", "notes"],
  "notes": "Plan: sell spice at Ombar, buy cloth, upgrade done."
}
```
Hidden: current prices at ports the model is not in, the event schedule, rival cargo, exact patrol positions
outside sighting, and the RNG. Every engine message string is audited so it cannot leak hidden fields.

### Actions (one tool `act`, discriminated union, 8 verbs)
```json
{"action": "trade", "orders": [{"side": "sell", "good": "spice", "qty": 40}, {"side": "buy", "good": "cloth", "qty": 60}]}
{"action": "sail", "to": "Ombar"}
{"action": "divert", "to": "Vesh"}            // only during an interrupt; "continue" keeps course
{"action": "buy_info", "port": "Ombar"}       // 60g + 0.5 day, returns current prices at one port (tune)
{"action": "repair", "hull": 28}              // flat cost per hull point, any port (tune)
{"action": "upgrade"}                          // one-time hold upgrade
{"action": "wait", "days": 2}
{"action": "respond", "choice": "fight|flee|pay"}
```
`notes` is an optional field on any action (free, ≤400 tokens). A trade batch holds ≤4 orders.
- **Invalid action** (schema, illegal target, unaffordable): not executed, costs 1 day, and the error is explained in
  `last_action_result`. No silent fixing.
- **Unparseable or missing tool call:** 1 retry with the error. Then `wait 1`, counted. 5 consecutive failures abort
  the run as `harness_failure`, which is reported separately and never as a game loss.
- **Transport errors** (timeouts, 5xx): retried by the harness, cost no game time, logged.

### Encounters
A pirate attack shows `p_win`, `p_flee` and the toll. `fight` win: no loss, small bounty. `fight` loss: hull −40,
cargo −50%. `flee` fail: the attack resolves as a fight loss. `pay`: lose the toll (≈15% of cargo value) for sure.
No single roll may cost more than 25% of current net worth. Encounters are defensive only. The player never
initiates attacks, which also removes the safety-refusal confound.

### Ship
One ship. Hold 60, wage 20 g/day. One upgrade: 1,500g → hold 100, wage 30 g/day *(tune)*. Hull 0-100. At hull 0 the
ship sinks and the episode ends (§6 records R2's dissent). Starting gold 1,000 *(tune)*.

## 3. Random elements and seeding

**RNG:** counter-based, keyed streams: `rng(stream, *keys) = numpy Philox(hash(master_seed, stream, *keys))`. No global
RNG, no wall-clock reads.

| Stream | What it drives | Key | Action-dependent? |
|---|---|---|---|
| `map` | 10 ports, graph (degree 2-4, edges 2-6 days), 3 zones, each port's 2 produced / 2 demanded goods, base prices ±30%, names | `(seed)` | No |
| `market` | Mean-reverting (OU) noise σ≈4%/day, seasonal drift ±25% on a 90-day cycle with per-seed phase, keyed shocks | `(seed, port, good, day)` | No |
| `weather` | One Markov chain per zone: calm 0.7×, fair 1.0×, strong 1.2×, storm 0.6× + 5-20 hull damage; 2-day forecast 70% accurate | `(seed, zone, day)` | No |
| `rivals` | 2 rival merchants on itineraries **precomputed at reset** from world-only prices; their sales enter the base price layer as gluts | `(seed, rival)` | No |
| `patrols` | 3 pirate patrols on keyed zone routes; encounter hazard per patrol per day in the same zone | `(seed, patrol, day)` | No |
| `events` | Closure (port shut 8-15d, then +40% demand), boom (+40-80%, 10-20d), glut (−30-50%, 5d half-life recovery), pirate surge (zone patrol density ×3 for 10d, announced 1-2d ahead) | `(seed, day)` | No |
| `encounter` | Fight / flee roll | `(seed, day, encounter_id, choice)` | Yes (deterministic) |

**Prices are two layers.** `base[port][good][day]` is fully exogenous (OU + drift + shocks + events + rival sales),
precomputed at reset, and identical for every model. `player_impact` is the player's own trades (−1.5% per 10 units
sold, symmetric on buys, half-life 5 days) and affects only that player. `price = base × (1 + player_impact)`, with an
8% bid/ask spread.

Result: on seed 17, every model faces the same storms, events, rival gluts and base prices on every day, wherever it
sails (common random numbers). Same seed + same action log = identical trajectory. Tests enforce both (§4).

## 4. Scoring and cross-model comparison

**Net worth at the end** (day 150 or sinking):
`NW = gold + Σ cargo_qty × 0.8 × ref_price(good) + 0.5 × upgrade_cost × [upgraded]`.
`ref_price` is a fixed per-seed reference basket, so a last-day spike cannot inflate the score. The 0.8 haircut makes
end-game hoarding worse than selling. Hull is not counted. If the ship sinks, NW = gold on hand, floored at 0.

**Build update (pass 0 gates):** dissent trigger 2 fired: G3 dropped 25% of seeds, mostly because greedy sank. The primary
score now uses the **pooled denominator** `S = (NW_model − NW_random) / mean_kept_seeds(NW_greedy − NW_random)`.
G3 now drops a seed only if `max(NW_greedy, NW_cautious) − NW_random < 0.25 × starting gold` (a degenerate world, not
greedy's bad luck). The original per-seed formula below is kept for the record.

**Primary score, per seed (original):** `S = (NW_model − NW_random) / (NW_greedy − NW_random)`.
- `NW_random` = the mean of 10 uniform-random legal-action runs on that seed.
- `greedy` = sail to the port with the highest last-known bid for the held good, ignoring age, weather and risk;
  always fight. It is fixed by a one-paragraph spec and never tuned.
- **Aggregate:** interquartile mean (IQM) over seeds, with a 95% paired bootstrap CI over seeds.
- **Model vs model:** paired per-seed differences, bootstrap CI and probability of improvement. Only claim "A > B" when
  it holds in ≥95% of seed resamples.
- `cautious-greedy` (discounts by age, avoids forecast storms, pays tolls when p_win < 0.6, and calls `buy_info` on
  its destination when that quote is > 6 days old and the leg is ≥ 4 days) is reported as a reference line on the same
  scale. The `buy_info` rule makes sure at least one baseline uses that action, so the gates can tell whether its price is tuned sensibly (R3).
  Build update: cautious also pays when `fight_loss.sinks` is true. Its storm filter skips only when hull < 60. After that
  one threshold change, cautious is **frozen** like greedy, and G1 is passed by tuning the game, never the reference agent.

**Secondary metrics (reported, never blended in):** survival rate, max drawdown, invalid-action rate, parse-failure rate,
tokens per decision, mean decisions per run, and a pooled-denominator log score (R2) as a robustness column.

**Build update (after tuning pass 2):** config and baselines are frozen. Final acceptance = one gates run on fresh seeds
1000-1079, reported as-is. The test set becomes **80 private seeds** from a range not used in tuning, because the
careful-play edge is modest (+13% held-out, +27% pooled over 80 seeds) relative to seed noise. The "greedy 3-8× start"
target is dropped: shrinking margins hurt careful play more than greedy (greedy ends at 11-19× start). Seed ranges: 0-119 are
contaminated by tuning or verification; acceptance gate = 1000-1079; **dev = 3000-3009 (public), test = 2000-2079 (private)**. The test range is never used for tuning. It gets one baseline-only
gates run solely to produce `kept_seeds` for G3, and that run's other results are reported but not acted on.
Known limits: G4 is marginal (median top-route share 34-38%, and 28-45% of seeds are at ≥40%). G1 passed held-out seeds 40-119
by only 0.009.

**Acceptance result (V-final, pre-registered, seeds 1000-1079, run once): ALL PASS.** G1 margin 0.156 (needs 0.15), paired CI
[598, 4697]; G2 19.9%; G3 0/80 dropped; G4 median 33% (22/80 ≥ 40%); G5 greedy sinks 14%, cautious 0%. 22/22 tests,
including cross-process determinism. Frozen: baselines sha1 2ea08efc, Config.hash f002ed3aec00d0c8. tradewinds/ 2,367 LOC.

**Seeds (original plan):** 10 public dev seeds, 30 private test seeds, 1 run per seed per model, temperature recorded. Pilot rule:
after 2 cheap models play, compute σ_d of paired differences. n = (2.8 σ_d / 0.15)². If n ≤ 30, keep 30. Extend up
to 60 if needed. Above 60, reduce game variance (shock sizes, event rates) instead of adding seeds.

**Acceptance gates.** These are baselines only, run on 40 candidate seeds before any paid model run.

| Gate | Pass condition |
|---|---|
| G1 Separation | Paired 95% CIs of (greedy − random) and (cautious-greedy − greedy) both exclude 0, and, pooled over seeds, (NW_cautious − NW_greedy) ≥ 0.15 × (NW_greedy − NW_random), which uses the same anchors as the score instead of a raw ratio (R2) |
| G2 Flip rate | ≥15% of decision points where greedy-on-observation and greedy-on-true-state (true prices and realized weather at the next decision point) pick different actions |
| G3 Seed screening | Drop seeds where `NW_greedy − NW_random < 0.25 × starting gold`. If >20% are dropped, fix the generator; do not screen harder |
| G4 No dominant loop | cautious-greedy's most-used route earns < 40% of its profit |
| G5 Risk sanity | A do-nothing agent ends below its starting NW. cautious-greedy sinks on < 3% of seeds. greedy sinks on 5-25% |

**Tests (minimum):** golden determinism (same seed + log → same observation hashes), replay of a logged LLM run →
same score, CRN invariance (random and greedy on the same seed produce byte-identical exogenous logs), and fuzzing
200 seeds with no crash or negative gold, cargo or hull.

**Cost estimate** (illustrative price tiers, verify before budgeting): ~100-120 calls per run × (2.5k cached + 1.2k
fresh input, ~300 output) ≈ $1 per mid-tier run without reasoning, ~$4 with reasoning. 6 models × 40 seeds is about
$300 without reasoning and $300-1,500 with reasoning.

## 5. v1 scope

**In (~1.9k LOC Python, 3-4 days):**

| Module | LOC | | Module | LOC |
|---|---|---|---|---|
| rng.py | 50 | | observe.py | 120 |
| worldgen.py | 150 | | agents/ (Anthropic + OpenAI-compatible adapters, retry, harness_failure) | 180 |
| economy.py (two-layer prices, depth, spread, drift) | 155 | | runner.py (parallel seeds, JSONL log, replay) | 120 |
| weather.py (zone chain + forecast) | 80 | | baselines.py (random, greedy, cautious-greedy, do-nothing) | 160 |
| actors.py (2 rivals, 3 patrols) | 150 | | score.py | 80 |
| events.py (4 types) | 90 | | gates.py (G1-G5 + flip proxy) | 140 |
| encounter.py | 70 | | tests/ | 120 |
| engine.py (step, voyages, interrupts, validation, legal_actions, buy_info) | 330 | | **Total** | **~1,995** |

Day plan: D1 rng, worldgen, economy, weather. D2 actors, events, encounter, engine. D3 observe, agents, runner,
baselines, score. D4 tests, gates, one tuning pass, smoke run with 1 cheap model on 3 dev seeds.

**Explicitly out of v1:**
- Mode B (token-cost clock) and Mode C (wall-clock): v2 secondary tracks, reported as a delta from Mode A, never blended.
- Arrival orders / `min_price` limit orders: inert in Mode A; return with Mode B.
- Rumors and reliability tiers; a second `buy_info` tier.
- Nations, reputation, war, privateering or any player-initiated attack; crew, morale, mutiny, provisions.
- Delivery contracts (first v2 candidate); multiple ship classes or a second upgrade; fleets.
- Compass wind and bearings; coordinates or grids; tactical combat, maneuvers or sub-loops.
- Action-dependent (copycat) rivals; respawn bank.
- MCTS or full-information oracle; per-mechanic ablation (B7); consistency replays; scripted probes; prompt-paraphrase
  ablation; non-violent variant.
- Full conversation history; multi-agent (model vs model); graphics, UI or leaderboard site.

## 6. Open risks and unresolved dissent

**Risks**
1. **A script beats every model, or every model ties.** G1 and G4 prove that information pays before we spend money,
   but they cannot prove there is headroom above cautious-greedy. Without an oracle (cut), we only learn about
   headroom after the pilot. Accepted for v1. B7 ablation and an oracle are the v1.1 tools.
2. **Balance takes longer than 4 days.** R3's caveat stands: 3-4 days buys a deterministic engine and the gates, not
   a balanced game. The rule is to tune numbers only. If gates still fail after two tuning passes, escalate to the
   user instead of adding features.
3. **The flip proxy is a proxy.** G2 uses greedy, not an optimal policy, so it can over- or under-count real flips.
   It catches "information is decoration", and that is all it is for.
4. **Sinking variance.** See dissent 1.
5. **Resolution (measured during the build, R2).** The paired per-seed SD of S is about 0.78, about 3× the phase-1 assumption,
   because trajectories diverge early and then compound. At 80 seeds, only gaps of about ΔS ≥ 0.25 are reliably resolvable;
   `score --compare` reports closer pairs as ties. Most of cautious's edge comes from risk (mean ΔS +0.82 on seeds where greedy
   sank, +0.13 on the rest). The pure information-handling edge is small, and v1.1 should strengthen it. v1.1 work: cap compounding (not margins), then re-measure SD on a cheap LLM
   pair before any frontier spend.
6. **Refusals and harness quirks** are tracked as `harness_failure` and invalid-action rates, separately from score.

**Dissent not fully resolved**
1. **R2: "sinking ends the episode" should become tow-to-port** (lose cargo, pay 25% of gold, hull 30). R2's argument:
   sinking is the last bimodal outcome and conflicts in spirit with the 25% cap. **Kept sinking (R1 and R3 vote to keep it;
   ruin must be reached through several visible chosen risks).** G5 bounds the sink rate. **Trigger:** if G5 fails
   (cautious-greedy sinks ≥3%), switch to R2's tow rule. It is the same LOC.
2. **R2: the reference "1.0" should be cautious-greedy, not greedy**, because greedy's sinkings make the per-seed
   denominator noisy, and G3 may drop seeds because of greedy's bad luck (which would also bias the seed set toward
   storm-light worlds). **Chose greedy (R1 and R3):** it has a fixed definition, while cautious-greedy is tuned by us
   and would move "1.0" with every balance change. **Trigger:** if G3 drops >20% of seeds, or if the dropped seeds are
   mostly ones where greedy sank, switch to R2's pooled denominator `mean_seeds(NW_greedy − NW_random)`.
3. **R3: cut `buy_info` entirely.** R3 argued that stale quotes plus destination choice already test the value of
   information. **Kept a single tier (R1 and R2):** it is the only *active* value-of-information decision ("pay 60g and
   half a day to refresh a quote before a 5-day leg"), and without tiers it costs about 30 LOC, funded by cutting arrival
   orders. If G2 passes without it, it can be removed in v1.1 by ablation.
4. **Horizon 150 (R1, R2) vs 180 (R3).** Chose 150: with one upgrade, ~110 days remain after a day-40 upgrade, and that
   still covers more than one 90-day price regime change. Revisit if the pilot shows cautious-greedy's lead still
   growing at day 150.
5. **R2 kept arrival orders in its must-have list.** Cut 2-1: in Mode A arrival is already a decision point with fresh
   prices, so `min_price` never triggers.

## 7. Which proposals were used and why

| Source | Used | Why |
|---|---|---|
| **R1** Proposal A "Trade Winds" | Core game: port graph, goods, stale prices with age, market depth + recovery, storms with forecast, visible fight/flee/pay odds, one ship upgrade, seasonal drift; the "uncuttable mechanics" test; G5 do-nothing check; arrival-orders cut | The only proposal with concrete flip examples showing that new information changes the best action. It is also the closest match to the brief's named random movers |
| R1 Proposals B (FTL-like) and C (logistics) | Not used, except contracts listed as the first v2 candidate | B: win/lose scoring and hidden-then-revealed information, not continuously changing information. C: solvable by an OR solver and has no adversarial movers |
| **R2** methodology | Keyed Philox CRN streams, logical clock, observation design with bounded lists, `legal_actions`, notes as memory, invalid-action and `harness_failure` policy, IQM + paired bootstrap, dev/private seed split, pilot rule for seed count, flip-rate idea, 0.8 liquidation haircut and upgrade resale | This is what makes it a benchmark rather than just a game: fair pairing across models, reproducibility, interpretable scores |
| R2 Mode B token clock | Moved to v2 | All three agreed that it is not comparable across providers that hide reasoning tokens, has no bite at day-granularity ticks, and that an arbitrary K would decide the ranking |
| **R3** feasibility | The 1.9k-LOC module plan and day plan, 4-event set, zone wind/storm chain, exogenous rivals from world-only prices, 25% single-roll cap, CRN-invariance test, gates G1-G4 and the buildable G2 proxy, the explicit out-of-scope list, and the "tune numbers, don't add mechanics" rule | It enforced the few-days constraint. It is the reason v1 is ~2k LOC instead of 3.6-4.4k |
