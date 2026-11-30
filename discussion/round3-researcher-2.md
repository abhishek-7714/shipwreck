# Round 3: researcher-2 (benchmark methodology): final votes

I accept the settled list and R3's 1,910 LOC baseline. Additions below name what they displace.

## Votes

1. **Horizon: 150 days.** With one upgrade (vote 2), an upgrade on day ~40 still has ~110 days (about 2.5 payback
   windows at R1's ~40-day payback) and still spans one 90-day price regime change. R1's 180-day argument depends
   on a second upgrade, which I vote to cut. 150 days also costs ~17% less than 180.
2. **Ship: one upgrade (R3).** A second upgrade adds compounding, and compounding widens seed variance as much as skill
   (one early glut then compounds for 140 days). One upgrade keeps the long-horizon "invest now or keep cash"
   decision at lower variance and less code.
3. **buy_info: keep a single tier, cut the reliability tiers.** Pay a fixed fee plus 0.5 day for the current prices at one
   remote port. This is the most direct value-of-information decision in the game: it tells us whether the model
   knows when stale data is too stale to bet on. Reliability tiers add a second
   probability layer that rewards prompt-reading more than judgement. Cost is about 25 LOC. **Displaces:** the second rival merchant
   (actors.py 150 → 125). One rival plus gluts plus OU noise is enough to move prices.
4. **Wind: per-zone speed multiplier (R3).** It is keyed by (zone, day) and changes ETA, so it can flip a route choice.
   It costs about 15 LOC with no bearing geometry. A global direction needs angle-to-edge math and one global wind, which
   moves every route at once, so it flips fewer relative choices than per-zone variation.
5. **Primary score: linear per-seed with G3 screening (R3). I withdraw pooled log.** R3 is right that log
   compresses the top, which is where frontier models will sit. With a 150-day horizon and one upgrade, compounding is
   capped, so the windfall-seed problem that motivated log is much smaller. G3 bounds the denominator and IQM handles
   outliers. Condition: G3 screens on the reference baseline chosen in vote 6.
6. **Reference "1.0": cautious-greedy.** The reason is variance, not prestige. Plain greedy ignores storms and
   pays no tolls, so it sinks or takes big losses on some seeds (R1 expects a greedy sink rate of 5% or more). That makes the per-seed
   denominator `NW_ref − NW_random` noisy. G3 would then throw away seeds because of *greedy's bad luck*, not because
   the world is degenerate. Cautious-greedy is a stabler anchor, and "1.0 = uses age and risk sensibly" is a more
   meaningful bar for an LLM to clear. Greedy stays in as a gate baseline (G1).
7. **Gates (5) for v1:**
   - **G1 Separation:** the paired 95% CIs of (greedy − random) and of (cautious − greedy) both exclude 0.
   - **G2 Flip rate ≥ 15%:** R3's buildable proxy using cautious-greedy's chosen destination before and after interrupts.
   - **G3 Seed screening:** drop a seed if `NW_cautious − NW_random < 0.25 × starting gold`. This is fixed before any model runs.
   - **G4 No dominant loop:** cautious-greedy's top route carries less than 40% of its profit.
   - **G5 Idle drain (R1's B3):** a do-nothing agent ends below its starting net worth. It is a one-line baseline and catches the
     "wait in port" exploit, which no other gate detects.

   B5 (effect size) is covered by G1's CI. B7 (per-mechanic ablation) and B9 (oracle headroom) go to v1.1, because they need
   an oracle or many extra runs.

## Must-have mechanics (ranked)

1. **Keyed CRN exogenous timelines** (Philox streams, precomputed weather, events, itineraries) **plus the CRN-invariance test.**
   Without this, paired comparison and every number below are invalid.
2. **Stale remote prices with `age_days`, plus arrival orders with `min_price`.** This is the core of the real-time information test.
3. **Mid-voyage interrupts** (storm forecast change, patrol sighting, event) that force a re-plan decision.
4. **Market depth with recovery, plus bid/ask spread.** These remove the single-loop exploit and reward splitting sales.
5. **Encounters: fight, flee or pay with shown odds, one keyed roll, 25% loss cap.** This is risk pricing, not a lottery.
6. **Zone storms with a 70%-accurate 2-day forecast, plus a per-zone speed multiplier.** These are the most frequent source of flips.
7. **Four event types** (closure, boom, glut, pirate surge). These are the re-planning shocks.
8. **One ship upgrade plus a flat daily wage.** This is the only long-horizon investment, and the wage is the drain that makes idling cost money (G5).

(A single-tier `buy_info` is my ninth item. It is in, through vote 3, at no net LOC cost.)

## One settled item I would still cut

**"Sinking ends the episode."** It contradicts the settled 25% loss cap. A sinking is a near-100% loss, and it is the
only bimodal outcome left in the game, so it is the biggest source of seed variance in a linear score. Replace it with:
**at hull 0 the ship is towed to the nearest port, all cargo is lost, salvage costs 25% of gold, and the voyage
resumes with hull set to 30.** That costs the same LOC (the termination branch becomes a relocate-and-charge), keeps scores
continuous, and still punishes recklessness heavily. If the leader keeps sinking, then gate the sinking rate:
cautious-greedy below 3% and greedy at 5% or more (R1's B8). Otherwise G3 will quietly drop the seeds where the reference
baseline sank.

## LOC ledger vs R3 baseline (1,910)
| Change | Δ LOC |
|---|---|
| Single-tier `buy_info` (engine + observe) | +25 |
| Drop the second rival (actors.py) | −25 |
| Gate G5 (do-nothing baseline + check) | +10 |
| Simplify G3/G4 to one reference baseline (score/gates) | −10 |
| Tow instead of sink | 0 |
| **Net** | **0** (still ~1,910) |
