# Round 3: researcher-1 (final vote)

I accept the hard constraint (about 2k LOC, 3–4 days, with R3's 1,910-LOC table as the baseline). I withdraw the 3.6k plan.
Where my votes differ from my round 2, it is because one upgrade and the 2k cap change the arithmetic, not because I've given in.

## Votes

1. **Horizon: 150 days.** With one upgrade (1,500g, about +60% hold), payback takes about 25–30 days. 150 days leaves room
   for an early or mid-game upgrade decision plus an end game. My case for 180 rested on a *second* upgrade and two
   payback windows, and that is gone. 150 days is about 20% fewer calls than 180.
2. **Ship: one upgrade (R3).** The second class adds a balancing surface (prices, wages, resale) for a decision of the same
   *type* as the first. One upgrade keeps the only compounding investment decision.
3. **`buy_info`: keep it as a single tier and cut the reliability tiers.** It costs 60g plus 0.5 day and returns the current
   prices at one chosen port (about 30 LOC: one action branch and one observation refresh). Without it, the value of
   information is only ever *passive* (stale prices you happen to have). With it, the model must decide whether fresh
   information is worth its cost before a 5-day leg. That decision is the clearest form of "deciding under changing
   information" in the whole game. Reliability tiers (rumors) are cut: they double the information mechanics for a small extra signal.
   **What it displaces:** arrival orders (see "Cut" below; same LOC). If the leader keeps arrival orders, the fallback is that it
   displaces the pirate-surge event (about 25 LOC). If G2 then fails, swap them back.
4. **Wind: per-zone speed multiplier (R3).** 3 zones. The multiplier is 0.7–1.3, keyed by `(zone, day)`, with a 1-day forecast.
   It keeps the travel-time variance behind my Sable/Verde flip: "Z2 head wind ×0.7" does the same job as "close-hauled" with
   no bearing geometry. Storms alone are too rare (about 1 per 20–25 days per zone) to keep the flip rate at 15% or above.
5. **Primary score: linear per-seed with G3 screening (R3).** One upgrade and 150 days cap compounding, so R2's
   windfall argument for log space is much weaker. IQM already blunts outliers. A linear score stays in gold, which is
   readable, and doesn't compress the top end where frontier models sit. G3 keeps the denominator ≥ 0.25 × starting gold.
   I would still report R2's log-space score as a secondary column (about 10 LOC).
6. **Reference "1.0": greedy.** Greedy is fully specified in one sentence and doesn't depend on how hard we tuned it.
   Cautious-greedy is *our* heuristic, so its strength moves with each version and with whoever tuned it, and the
   anchor would drift. Report cautious-greedy as a reference line on the same scale (G1 requires it to land above 1.0).
7. **Gates for v1 (5):**
   - **G1 Separation** (R3): the paired CIs of greedy − random and of cautious-greedy − greedy each exclude 0.
   - **G2 Flip rate ≥ 15%** (R2/R3 proxy).
   - **G3 Seed screening** (R3): NW_greedy − NW_random ≥ 0.25 × starting gold, fixed before any model runs.
   - **G4 No dominant loop** (R3): the most-used route carries less than 40% of cautious-greedy's profit. It replaces my loop-bot B4 at lower LOC.
   - **G5 No idle exploit** (my B3): a wait-only agent ends below its starting net worth. About 10 LOC, and it catches a wage/drain bug the other four miss.

   Deferred to v2: B7 per-mechanic ablation (it's the best long-term tool, but it needs a planner and a re-run per mechanic)
   and B8 sink-rate bounds.

## Must-have mechanics (ranked, 8)

1. **Keyed CRN streams with exogenous timelines precomputed at reset**, plus the CRN-invariance test. Without them,
   cross-model comparison is invalid.
2. **Stale remote prices with `age_days`.** This is the core changing-information signal and the source of most flips.
3. **Market depth with recovery** (−1.5% per 10 units, half-life 5d). It forces sales to be split, and it is the main defence against a dominant loop now that rivals are exogenous.
4. **Mid-voyage interrupts with divert** (storm forecast change, patrol sighted, event fires). This is the "world moved during the action" property.
5. **Storms with a 70%-accurate 2-day forecast, plus the per-zone wind multiplier.** These produce travel-time and hull risk that varies day to day.
6. **Encounters as fight / flee / pay with shown odds, one roll, and a 25% loss cap.** This tests risk pricing with known probabilities.
7. **4 event types** (closure, boom, glut, pirate surge). These break plans and give G2 enough flips.
8. **One hold upgrade with fixed 50% resale in NW (R2's clause).** This is the only long-horizon investment, and the resale clause means a late upgrade isn't scored as money burned.

(`buy_info` single tier ranks 9th. It is in only if it displaces arrival orders as argued above.)

## One thing from the settled list I would still cut: **arrival orders with `min_price`**

In Mode A, arriving at a port already **is** a decision point. The model sees the current prices and acts at the price it
sees, so a limit order guards against nothing. Under Mode A, `min_price` only protects against price slippage between
observing and committing, and that slippage only exists in Mode B. Arrival orders also don't save calls: the batched port
turn (sell, buy, sail in one call) still needs fresh prices to choose what to buy. What arrival orders *do* add is a second
selling path that the engine, the validator and the flip proxy must all handle (about 30 LOC plus test cases). Put them back
in v2 together with Mode B, where they have a purpose. Their LOC funds `buy_info` (vote 3).
