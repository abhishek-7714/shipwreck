# Round 1 — researcher-1 (game design and genre)

Question: what game should we build, and which mechanics make an AI decide well under changing,
partly random information?

## 0. Survey of candidate genres

Each row scores how much the genre's decisions depend on reading changing state, how much it rewards skill over luck,
and how cheaply it turns into text.

| Genre / example | Real-time decisions | Random movers | Separates strong vs weak? | Text-friendliness |
|---|---|---|---|---|
| **Sailing + trading + combat** (Sid Meier's *Pirates!*, *Uncharted Waters*, *Taipan!*) | where to sail, what to buy/sell, fight or flee, when to repair, which rumor to chase | wind, prices, rival ships, storms, plague/war events, crew morale | **High** if price info is partial and stale; weak if one trade route dominates | **High**: ports form a graph, ship has ~6 numbers, cargo is a small table |
| **Pure trading sim** (*Taipan!*, *Patrician*, *Port Royale*) | buy/sell/route | prices, events | Medium: tends to collapse to "find the best loop and repeat" | Very high |
| **Roguelike** (*FTL*, *Slay the Spire*, *Into the Breach*) | path choice, resource spend, risky events | encounter draws, event outcomes, loot | High in FTL (long-horizon resource triage); StS needs card knowledge, which tests memorized meta | Medium: FTL combat is real-time with a spatial layout, hard to put in text without simplifying |
| **Fog-of-war tactics** (*XCOM*, *Into the Breach*) | unit moves, risk of exposure | hit rolls, enemy spawns, hidden units | High, but mostly *spatial* reasoning | Low–medium: grids eat tokens (a 20×20 grid is ~400 cells per turn) |
| **4X / strategy** (*Civ*, *Stellaris*) | build orders, expansion, war | barbarians, events, AI rivals | High, but runs are 300+ turns and huge state | Low: state is too large; a run is expensive |
| **Emergent colony sim** (*RimWorld*, *Dwarf Fortress*, *Oxygen Not Included*) | job priorities, triage, defense | raids, weather, illness, mood breaks | High, rewards triage under pressure | Medium: many entities; many small actions per turn |
| **Ops/logistics sim** (*Mini Metro*, airline or freight tycoon) | route capacity, dispatch | demand spikes, breakdowns | Medium–high | High |

Takeaways that shape the proposals:
1. **Spatial grids cost too much in text.** A graph of named nodes with distances is enough and keeps observations under ~1.5k tokens.
2. **Pure trading turns into finding one loop and repeating it.** It needs disruptions (events, rivals that crowd out a route, decaying info) or it stops testing adaptation by about day 60.
3. **Combat cannot be a coin flip.** If one bad roll ends a run, the score measures luck. Combat must be a *decision* (engage / flee / negotiate / pay toll) with odds the model can estimate from visible stats.
4. **"Real-time" should mean simulated time, not wall-clock time.** Wall-clock time punishes slow API latency, not bad decisions. Every action costs in-game time, and the world moves during that time. I'll argue this hard if anyone proposes wall-clock time.

---

## Proposal A: "Trade Winds", a Pirates!-style sailing, trading and privateering sim (RECOMMENDED)

### World
- **12 ports** on a weighted graph (Caribbean-like layout, fictional names). Edge length is 1–6 days of sailing at base speed.
- **4 nations** (control ports; relations change), **6 goods**: Sugar, Rum, Tobacco, Cloth, Muskets, Spices.
  Each port has a `produce` set (cheap) and a `demand` set (expensive).
- Horizon: **365 in-game days**. A decision is made at each *decision point*: on arrival at a port, at sea when an event interrupts, or every 2 days at sea if the agent asked to be woken.

### Player state (all visible)
`gold, day, ship{type, hull 0–100, cannons, speed, cargo_cap}, crew{count, morale 0–100, wages/day}, cargo{good: qty, avg_cost}, reputation{nation: -100..100}, location / heading, known_prices{port: {good: (price, age_days)}}, rumors[]`

### What moves randomly (seeded, one RNG stream per subsystem)
| Subsystem | Process | Numbers |
|---|---|---|
| **Wind** | Direction is a random walk over 8 compass points. Strength 0–4 follows a Markov chain. | Speed multiplier 0.5×–1.5× depending on angle to the edge's bearing. Shifts every 12h. |
| **Prices** | Mean-reverting (Ornstein–Uhlenbeck) around a per-port base, plus shocks | σ ≈ 4%/day. Each of the agent's sales pushes the price down by ~1.5% per 10 units (market depth), and the price recovers with a half-life of 5 days. |
| **Rival traders (4)** | Scripted greedy AI captains with their own routes | They sell into the same ports, which pushes prices down. Their positions show only within 1 edge, or through rumors. |
| **Pirates / navy patrols (3–6)** | Wander the graph with a target bias | Strength is visible on sighting. Encounter chance on an edge is per patrol and per day. |
| **Weather** | Storms are generated per region, last 2–5 days, and drift | A storm adds a 2–3× chance of hull damage and slows travel. The forecast shows a 60%-accurate warning 2 days ahead. |
| **Events** | Poisson, about 1 per 10 days | War between nations (closes ports, makes privateering licenses valuable), plague (port closed 15 days, then demand spike), harvest boom/bust (±40% price shift for 20–40 days), treasure-fleet rumor. |
| **Crew** | Morale drifts down at sea and with unpaid wages, up with shore leave and wins | At morale < 25, desertion is 5%/day. At morale < 10, mutiny risk. |

### Partial information (where judgment gets tested)
- **Prices are known only when you are in port, plus rumors.** `known_prices` carries an `age_days` field, so the agent must discount stale data. Prices keep moving while it sails a 5-day leg.
- **Rumors** ("Spices fetch 3× in Port Verde", "Pirate brig near the Serpent Isles") are true with a probability that depends on source: tavern 55%, merchant guild 80% (costs 50g).
- **Rivals are hidden** until they are within 1 edge.

### Actions (small, typed)
```
sail(to_port)                     # sets course; the world simulates until arrival or interrupt
buy(good, qty) / sell(good, qty)
repair(amount) / hire(n) / pay_crew() / shore_leave(days)
buy_info(port|region)             # pay for fresh prices or rumors
upgrade_ship(type) / buy_cannons(n)
on encounter: fight | flee | parley(offer_gold) | surrender_cargo
wait(days)                        # sit in port while events resolve
```
About 10 verbs. Every one is a JSON object, validated, and an illegal action costs 1 day (no crash).

Combat resolves in one step with an odds formula the agent can see: `p_win = f(cannons, hull, crew, morale, wind_advantage)`.
Fleeing succeeds with `g(speed_ratio, wind)`. The agent sees both probabilities before it chooses. This makes combat a risk-pricing decision, not a dexterity minigame.

### Score
`final_net_worth = gold + cargo at mean price + ship value − debt`, reported as a **ratio over a seeded greedy baseline on the same seed**.
Side metrics: number of bankruptcies, ruin probability, decisions per day, illegal-action rate.

### Why it tests real-time decisions
- Every `sail` is a bet on **future** prices from **stale** observations, while rivals and shocks move the market during the trip.
- Events break plans mid-voyage. If war breaks out on day 140 with 300 muskets in the hold, a strong agent reroutes to the warring nation's port. A weak agent finishes the old plan.
- Interrupts at sea (patrol sighted, storm forecast) force quick re-planning on new information.
- The long horizon is real: crew wages and hull decay are constant drains, and upgrading the ship early compounds income.

### What separates strong from weak play
| Weak agent | Strong agent |
|---|---|
| Trusts a 20-day-old price | Discounts by age, buys info before long hauls |
| Dumps 200 units into a shallow market | Splits sales across ports (market depth) |
| Ignores the storm warning and loses 40 hull | Waits 1 day or detours |
| Fights at p_win = 0.45 for 300g of loot | Fights only when EV > 0 after hull repair cost |
| Lets morale fall to 20 and loses crew | Times shore leave at cheap ports |

### Concrete flip: new information changes the best action
**Day 87, Port Sable.** Hold: 120 Sugar bought at 18g. Crew wages are 40g/day.
Known prices: Port Verde Sugar **46** (age 3 days, 4 days' sail, beam reach); Tortuga Sugar **40** (age 9 days, 3 days' sail).

- *Before the update:* Verde gives 120 × (46−18) − 4 × 40 = **3,200g**. Tortuga gives 120 × (40−18) − 3 × 40 = **2,520g**. → `sail(Verde)`.
- *Update at the next decision point (half a day later, while still in port):*
  (1) The guild sells a rumor (80% reliable): "Rival Dutch convoy dumped 300 Sugar at Verde yesterday." With market depth of 1.5% per 10 units, that is about a −45% shock, so 46 → ~25, recovering with a half-life of 5 days to ~34 by arrival. Expected Verde price = 0.8 × 34 + 0.2 × 46 ≈ **36.4**.
  (2) The wind veers to NE. The Verde leg is now close-hauled (6 days). Tortuga is downwind (still 3 days).
- *After the update:* Verde gives 120 × 18.4 − 6 × 40 = **1,968g**. Tortuga still gives **2,520g**. → `sail(Tortuga)`.

An agent that re-reads state picks Tortuga. An agent that kept its earlier plan loses about 550g (about 20% of the trade), and it also spends 3 more days at sea, which means more pirate exposure.

**Second flip (combat):** A pirate brig is sighted. The shown odds are p_win 0.62 (loot ≈ 600g, expected hull loss 25 ≈ 250g to repair) and p_flee 0.70.
Flee is the better choice. Then the wind drops to strength 1, and since the brig has oars the shown p_flee falls to 0.35. Now `parley(offer 200g)` (shown acceptance 0.8) beats both. The odds are visible, so this tests whether the agent re-reads them, not whether it gets lucky.

### Main risk
**A dominant loop.** If one route (for example Sugar from A to B) is always best, the game stops testing adaptation.
Fixes: market depth with recovery, rivals that join profitable routes (they copy whatever pays best over their last 10 trades), base prices that drift over the year, and events that are guaranteed to hit the top routes.
Second risk: **too much variance from events.** Use common random numbers: every model plays the same N seeds (N ≥ 20), and agent actions never draw from the world RNG streams.

---

## Proposal B: "Expedition", an FTL-style roguelike crawl through a sector graph

### Core loop
Jump through 8 sectors × ~20 beacons. Each jump costs fuel. A pursuing "storm front" advances 1 column per 2 jumps (this sets the time pressure).
At each beacon you meet a draw from an event deck: merchant, distress call, hostile ship, anomaly, or an empty beacon.

### Randomness
- Map layout and beacon contents (hidden until scanned or visited; scanning costs 1 probe)
- Event outcomes are probabilistic choices with stated or partly stated odds ("Board the derelict: 60% salvage, 25% nothing, 15% ambush")
- Enemy loadouts and store inventories

### Decisions
Path choice against the front, spending scrap (repair vs upgrade vs fuel), whether to accept risky events, and when to stop exploring and run for the exit.

### Why it tests real-time decisions
The front removes beacons behind you, so each jump trades exploration value against getting caught.
The resource triage (fuel, hull, scrap, missiles) is a well-known test of planning.

### Concrete flip
At beacon 3-7 with fuel 4, hull 18/30, scrap 90. The plan is to buy the +5 hull upgrade (80 scrap) and jump twice to the scanned store at 3-12.
An event arrives: "Ion storm: the front advances +1 column this jump." 3-12 now falls behind the front in 2 jumps. Best action flips: spend 30 scrap on 3 fuel and take the 3-jump exit route, skipping the upgrade.

### Main risk
**Run variance and death spirals.** One bad sector ends a run, and the score is close to binary (win/lose).
It also rewards genre knowledge (models trained on FTL wikis) more than reasoning from the observed state.
In-run information is mostly hidden-then-revealed, not *continuously changing*. That is a weaker match for "state changes between decisions".

---

## Proposal C: "Harbor Master", a logistics / port-operations sim

### Core loop
Run a shipping company with 3–5 ships and a contract board. Each day, contracts appear ("deliver 80 Cloth to Port X by day 42, pay 2,400g, penalty 1,000g").
Dispatch ships, accept or reject contracts, and handle breakdowns.

### Randomness
Contract arrivals (Poisson), weather delays, port strikes, fuel price swings, and ship breakdowns (a per-ship failure hazard that rises with skipped maintenance).

### Decisions
Which contracts to accept (opportunity cost of capacity), fleet scheduling, when to do maintenance, and whether to pay a penalty or make a late delivery.

### Why it tests real-time decisions
New contracts arrive while ships are committed, so the agent re-plans with a continuous inflow. It is close to real ops work, which makes it a meaningful benchmark.

### Concrete flip
Day 35. Ship 2 is en route to fulfill contract X (2,400g, due day 42, penalty 1,000g). Ship 3 is idle.
Update: Ship 2's wear passes 85%, so the shown breakdown hazard jumps to 12%/day (about 57% over the 7 remaining days). Also, contract Y (3,800g, due day 40) is posted at a port 1 day from Ship 3.
Before: accept Y with Ship 3, keep Ship 2 on X. After: Ship 3 can't cover both. The best action is now to send Ship 2 to dry dock, give Ship 3 contract Y, and accept the 1,000g penalty on X. The expected loss from a breakdown on X (0.57 × (1,000 + 1,500 tow cost)) is bigger than the penalty.

### Main risk
It is close to a scheduling/OR problem. A solver beats any LLM, so it measures "can the model act as an OR heuristic". It is also less vivid, and the multi-ship state grows fast.
It drops the adversarial element (no rivals who react to you).

---

## Recommendation: Proposal A, "Trade Winds"

Reasons:
1. **It matches the brief.** The user named *Pirates!*, and Proposal A has every random mover they listed (ships, prices, wind, rivals, events). B and C each lack at least two.
2. **Its information really changes over time**, rather than being hidden and then revealed. Price ages, moving rivals, drifting storms and mid-voyage events give the "state changes between decisions" property for free.
3. **The skill gradient is wide and measurable.** Net worth is a continuous score (not win/lose). It goes from a random agent (likely bankrupt) to a greedy baseline to a strong planner. That spread is what lets the benchmark rank models.
4. **It fits text well.** A graph of 12 ports and about 10 verbs gives an observation of about 800–1,500 tokens. 365 days at about 1 decision per 1.5 days is about 150–250 decisions per run, affordable across 20 seeds × several models.
5. **We can borrow from B and C.** B's "stated-odds event choices" go into the event system. C's "contract board" can be an optional income source (delivery contracts posted at ports), which adds commitment-vs-flexibility trade-offs.

### Proposal A against the leader's criteria
| Criterion | How A meets it |
|---|---|
| 1. Determinism | Python `random.Random(hash((seed, subsystem)))` gives one stream per subsystem: wind, prices, weather, events, rivals, encounters, rumors. Nothing reads wall-clock time. Rivals that react to the agent draw from their own stream, so the same seed plus the same actions gives the same trajectory. Different models will diverge where their actions differ, and that's the point. Exogenous streams (wind, weather, base-price drift, event schedule) stay identical across models. |
| 2. Information matters | See the two flips above. Each random mover (wind, price, rival, storm, event, patrol) has a hook that changes travel time, expected price, or shown odds, all of which feed directly into EV. |
| 3. Skill separation | Hypotheses to check with baselines before we lock N: **random** goes bankrupt or ends at ~0.3× starting worth (pays wages, buys at random, fights at bad odds). **Greedy** (sell where the known price is highest, ignore age, depth, wind, morale) ends at ~3–5×. **Planner** (EV with price aging, depth-aware selling, wind-aware routing, ship upgrade by day ~60) ends at ~10×+. Compounding (bigger ship → bigger cargo) widens the gap over 365 days. Seed spread is reduced by common seeds and by scoring the ratio to the greedy baseline on each seed. |
| 4. Text | Observation is about 800–1,500 tokens: 12 ports × 6 goods of known prices with ages is the bulk (~600). Actions: about 10 verbs as JSON, validated against a schema. |
| 5. Buildable | Python, headless, about 1,900 LOC: `worldgen` 200, `market` 150, `wind_weather` 150, `actors` (rivals and patrols) 250, `events` 200, `combat` 100, `engine` (tick loop, action validation, interrupts) 250, `render_obs` 150, `baselines` 250, `runner/logging` 150. About 3–4 days of work. |
| 6. Cost | About 200 decisions/run × (~2k input + ~300 output) ≈ 400k in / 60k out per run. 20 seeds × 5 models = 100 runs ≈ 40M in / 6M out tokens. At typical $3/$15 per M that is about **$210** for the whole matrix, or less with prompt caching of the static rules block (~1k tokens). |
| 7. Anti-memorization | Per-seed procedural generation: port graph (12 nodes placed by Poisson-disk sampling, edges from a Delaunay graph pruned to degree 2–4), each port's 2 produced and 2 demanded goods, base prices ±30%, and nation ownership. There is no fixed "best route" to memorize. Exploit checks: depth caps buy-low/sell-high churn in one port, and the `wait` loop pays wages with no income. |

### Design rules I'd lock in now (for the decision doc)
- **Simulated time, not wall-clock time.** Each action has a day cost. Thinking time is free, but the world moves between decisions according to the action's duration.
- **One RNG stream per subsystem**, seeded from `(run_seed, subsystem_name)`. The agent's choices must not shift the wind or price draws, so two models on seed 7 face the same weather on day 100 wherever they are.
- **Visible odds for combat and flight.** No hidden coin flips that decide the run.
- **Baselines ship with the game:** random, greedy (best known-price spread), and a heuristic planner. Scores are reported relative to them.
- **No unrecoverable early death.** The ship can be lost, but the agent keeps 20% of its gold as a "bank" and can buy a sloop. This keeps scores continuous.

### Open questions for the other researchers
- Interface researcher: should a `sail` auto-advance to arrival (fewer decisions, cheaper), or stop every N days? I lean toward auto-advance with interrupts.
- Evaluation researcher: is N = 20 seeds enough to separate models, given the event variance? We should simulate the baselines to measure score variance before fixing N.
