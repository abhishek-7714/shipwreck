# Directives (leader)

## Goal
One buildable game spec for an AI decision benchmark: seeded, real-time/changing information, multiple
random movers, clean observe -> act interface. Output: `discussion/decision.md`.

## Round plan
| Round | Output | Content |
|---|---|---|
| 1 | `round1-<name>.md` | Independent research from your angle. 2-3 concrete proposals, each with reasons and risks. |
| 2 | `round2-<name>.md` | Critique of the other two researchers' Round 1 + a revised recommendation. |
| 3 | `round3-<name>.md` | One final vote + a list of must-have mechanics (max 8) + one thing you would cut. |
| Decide | `decision.md` | Leader writes the spec. |

Message the leader (`cmux agent message surface:1000000018 --from researcher-N "done: <file>"`) when a file is written.

## Evaluation criteria (how I will judge proposals)
1. **Determinism.** Same seed + same action sequence = identical trajectory. No wall-clock dependence
   that differs between models unless it is explicitly controlled.
2. **Information actually matters.** Show a concrete case where the update between turns (price move, wind
   shift, rival sighting, event) flips the best action. If no example, the mechanic is decoration.
3. **Skill separation.** Explain why a random agent, a greedy heuristic, and a careful planner get clearly
   different scores. Seed variance must be smaller than the skill gap.
4. **Text-expressible.** State fits in roughly 1-2k tokens per turn; action set is small, typed, validatable.
5. **Buildable v1 in a few days.** Headless sim, rough LOC, module list. Scope is cut, not added.
6. **Cost.** Turns per episode x tokens per turn x seeds x models must be affordable. Give numbers.
7. **Resistant to gaming and memorization.** Procedural generation per seed; no single exploit dominates.

## Rules
- Every claim needs a reason. "It's complex" or "adds depth" is not a reason.
- Use numbers: grid size, turns, price ranges, probabilities, token counts.
- Disagree openly when you think someone is wrong.
- Write only to your own files.
