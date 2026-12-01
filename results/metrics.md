# Shipwreck: full metrics

Generated automatically after every run. First-pass seed(s): 3000. One seed is a smoke test, not a ranking (see the README's resolution note).

## Outcome, speed, effort and cost

| Model | Score S | Net worth | Outcome | Time / game | Sec / decision | Decisions | Output tokens | Tokens / decision | Cost / game | Score per $ | Invalid | Parse failures |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gpt-6.2-sol | 1.25 | 47,899 | survived | 7.8 min | 3.5 s | 136 | 16,013 | 118 | $1.37 | 0.9 | 0 | 1 |
| muse-wonder-1.0 | 1.03 | 39,399 | survived | 14.4 min | 7.0 s | 123 | 74,730 | 608 | $2.49 | 0.4 | 0 | 0 |
| claude-opus-5-5 | 0.98 | 37,562 | survived | 9.2 min | 4.8 s | 115 | 53,655 | 467 | $2.57 | 0.4 | 0 | 0 |
| muse-spark-1.3 | 0.93 | 35,638 | survived | 26.3 min | 11.9 s | 133 | 205,565 | 1,546 | $1.49 | 0.6 | 0 | 0 |
| claude-haiku-5-5 | 0.91 | 34,613 | survived | 11.7 min | 5.3 s | 133 | 119,465 | 898 | $0.10 | 8.9 | 0 | 2 |
| claude-sonnet-5-5 | 0.87 | 33,329 | survived | 6.4 min | 3.4 s | 112 | 34,204 | 305 | $0.99 | 0.9 | 1 | 1 |
| gpt-5.4-mini | 0.60 | 23,020 | survived | 36.6 min | 17.4 s | 126 | 279,428 | 2,218 | $1.48 | 0.4 | 1 | 0 |
| gemini-3.5-flash-lite | 0.00 | 143 | bankrupt day 27.5 | 1.6 min | 5.2 s | 18 | 1,143 | 64 | $0.03 | 0.1 | 0 | 0 |

## How each model played (behaviour, from the game logs)

| Model | Empty voyages | Hold fill | Idle at end | Losing sales | Pirates | Upgrade day | Repairs (hull) |
|---|---|---|---|---|---|---|---|
| gpt-6.2-sol | 7/44 | 97% | 2.5 days | 2/43 | pay x4 | 15.5 | 89 |
| muse-wonder-1.0 | 2/36 | 94% | 2 days | 2/37 | pay x7 | 21 | 36 |
| claude-opus-5-5 | 2/38 | 94% | 2.5 days | 0/37 | pay x11 | 22.5 | 76 |
| muse-spark-1.3 | 0/36 | 95% | 0.5 days | 3/30 | pay x3 | 34 | 14 |
| claude-haiku-5-5 | 10/44 | 91% | 0.5 days | 3/34 | pay x4 | 37 | 82 |
| claude-sonnet-5-5 | 12/44 | 93% | 13 days | 2/24 | pay x2 | 13.5 | 17 |
| gpt-5.4-mini | 13/40 | 94% | 1.5 days | 4/28 | pay x5 | 69.5 | 0 |
| gemini-3.5-flash-lite | 9/11 | 22% | - | 0/2 | none | 6 | 0 |

## Second pass: learning from mistakes (seed 3001)

| Model | Control | Self-reflection | Gain | Feedback | Gain | Cost of 3 games |
|---|---|---|---|---|---|---|
| muse-wonder-1.0 | 1.06 | 1.04 | -0.01 | 0.99 | -0.07 | $7.82 |
| claude-opus-5-5 | 0.86 | 1.05 | +0.20 | 0.92 | +0.07 | $7.56 |
| claude-sonnet-5-5 | 0.84 | 0.88 | +0.04 | 0.80 | -0.04 | $2.95 |
| muse-spark-1.3 | 0.81 | 0.91 | +0.11 | 0.37 | -0.43 | $3.95 |
| claude-haiku-5-5 | 0.55 | 0.86 | +0.32 | 0.53 | -0.02 | $0.28 |
| gemini-3.5-flash-lite | 0.52 | 0.92 | +0.40 | 0.36 | -0.16 | $0.52 |

## Metric definitions

| Metric | Definition |
|---|---|
| Score S | (net worth - random) / (greedy - random), pooled over seeds. 0 = random agent, 1 = scripted greedy trader. |
| Net worth | Gold + cargo at 0.8 x reference price + half the upgrade cost if bought, at day 150 (gold only if sunk). |
| Outcome | survived (played all 150 days), bankrupt (gold 0 with no cargo, game ends) or sank (hull 0, game ends). |
| Time / game | Wall-clock minutes for one game, including API latency. Varies with provider load. |
| Sec / decision | Time per game divided by decisions. |
| Output tokens | Tokens the model generated over the game, including reasoning. Reproducible measure of thinking effort. |
| Tokens / decision | Output tokens divided by decisions. |
| Cost / game | Estimated USD from logged token usage at list prices as of 2026-12-01 (tradewinds/pricing.py). |
| Score per $ | Score S divided by cost per game. Higher = more decision quality per dollar. |
| Invalid | Actions the engine rejected (each costs one in-game day). |
| Parse failures | Replies without a usable act tool call; recovered by the retry rule unless repeated. |
| Empty voyages | Share of voyages that left port with an empty hold. |
| Hold fill | Average share of hold capacity used on loaded voyages. |
| Idle at end | Days between the last trade and the end of a completed game. |
| Losing sales | Sales below the cargo's average purchase cost. |
| Pirates | Encounters and the choices made (pay / flee / fight). |
| Upgrade day | Day the hold upgrade was bought (- = never). |
| Learning gain | Second pass: variant score minus control score on the same new map. |

Price sources: [openai](https://developers.openai.com/api/docs/pricing), [gemini](https://aistudio.google.com/docs/pricing), [meta](https://dev.meta.ai/docs/pricing-rate-limits), [anthropic](https://platform.claude.com/docs/en/about-claude/pricing).
