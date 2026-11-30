# Round 3: researcher-3 (final vote)

Baseline: my 1,910 LOC table. Every vote below either costs nothing or names what it displaces.

## Votes

1. **Horizon: 180 days.** I concede to R1. An upgrade needs at least two payback windows plus one 90-day price-regime change.
   The extra cost over 120–150 days is about $0.3 per mid-tier run, and it adds 0 LOC.
2. **Ship: one upgrade.** With 180 days, a single upgrade is already a real "when" decision (day 20 versus day 90).
   A second class adds a balancing target and adds variance through compounding, while it tests the same skill again.
3. **`buy_info`: cut (both the tiers and the action).** Stale quotes with `age_days` plus the choice of destination already
   test the value of information. The reliability tiers need a true/false rumor generator, which is about 60 LOC. That has
   to displace something, and nothing in the baseline is less important. Revisit in v1.1 if gate G2 fails.
4. **Wind: per-zone speed multiplier, with storms as the top state of the same chain.** That is one Markov chain per zone:
   calm 0.7×, fair 1.0×, strong 1.2×, storm 0.6× plus hull damage. It has a 2-day forecast, about 80 LOC, and it is already in the
   baseline. R1's global *direction* needs edge bearings, which means coordinates, and coordinates are cut. Storms alone
   would drop the "wind" mover the brief asks for.
5. **Primary score: linear per-seed `(NW − rand)/(greedy − rand)` with G3 screening, aggregated by IQM.** The
   log-space version needs an `NW_floor`, and that floor sets how much a sinking costs compared with a weak run. That
   amounts to us choosing the model's risk appetite. The compounding that motivated log space is gone (one upgrade, 25% loss
   cap). R2's *pooled* denominator is a fine fallback if G3 rejects more than 20% of seeds. Report the pooled log score as a
   secondary.
6. **Reference "1.0": greedy.** It is a fixed, simple definition. Cautious-greedy is something we tune against the game, so "1.0"
   would move every time we change a number. Cautious-greedy is still used in G1 to prove that information pays.
7. **Gates (5)**, all run on baselines only, on 40 candidate seeds, before any paid run:
   - **G1 Separation** (R3 G1 + R1 B1/B2): paired 95% CI of (greedy − random) and of (cautious-greedy − greedy) each exclude 0,
     and cautious-greedy ≥ 1.15× greedy.
   - **G2 Flip rate ≥ 15%** (R2 / R1 B6): measured with the oracle-free proxy, which runs greedy on the observation and again
     on the true state at the next decision point, about 40 LOC.
   - **G3 Seed screening** (R3): drop seeds where `greedy − random < 0.25 ×` starting gold. If more than 20% are dropped, fix
     the generator.
   - **G4 No dominant loop** (R3 G4, cheaper than R1's B4 loop-bot): cautious-greedy's top route earns less than 40% of its profit.
   - **G5 Risk sanity** (R1 B3 + B8): a do-nothing agent ends below its starting NW, cautious-greedy sinks in under 3% of
     seeds, and greedy sinks in 5–25%. Do-nothing is about 10 LOC.
   - Cut for v1: B5 (redundant with G1's CI), B7 per-mechanic ablation (it needs a freeze flag for every mechanic; v1.1, and
     the best idea on the list), and B9 (no oracle exists).

## Must-have mechanics (ranked)

1. **Keyed CRN streams plus the CRN-invariance test.** Without these, nothing else can be trusted.
2. **Stale remote quotes with `age_days`.** This is the core changing-information signal.
3. **Multi-day voyages with mid-voyage interrupts** (forecast change, pirate surge, event) and a `divert` option.
4. **Market depth, recovery and spread** on the player's own trades. This kills the dump-and-repeat loop.
5. **Per-zone wind and storm chain with a noisy 2-day forecast.** This is the route-ETA risk.
6. **Exogenous rivals on itineraries plus 4 event types** (closure, boom, glut, pirate surge). These create gluts and breaks
   in the regime.
7. **Defensive encounters**: fight, flee or pay, with shown odds, one keyed roll, and a 25% loss cap.
8. **Daily wages plus one hold upgrade.** Wages drain an idle player; the upgrade is the single long-horizon investment.

## One settled item I would still cut

**Arrival orders with `min_price`, which I proposed myself.** Arrival is already a decision point in Mode A, so
the model can sell at the arrival port's *fresh* price, and the stale-quote bet is already made when it picks a
destination. Arrival orders add a second execution path, about 30 LOC, plus validation, and every baseline must also use them
or the comparison is unfair. All of that saves roughly one call per arrival. That is a cost optimization, not a decision
test. Defer it to v1.1 and spend the 30 LOC on G5 and the G2 proxy.
