# Project brief: AI decision-making benchmark game

## Goal
Build a game that works as a benchmark for evaluating AI models. The game must force a model to make
decisions from **real-time / changing information**, so it tests more than static question answering.
The same game will be run against several models and compared.

## Requirements (from the user)
- Complicated enough that decisions matter: resources, risk, trade-offs, long-horizon planning.
- Real-time information: the state changes while the agent is deciding or between decisions.
- **Multiple elements moving randomly**: ships, prices, weather/wind, rival actors, events. Randomness must be
  seeded so runs are reproducible and fair across models.
- Inspiration: Sid Meier's *Pirates!* (sailing, trading, fighting, ports, rival captains, weather, events).
  Open to other ideas if they fit the benchmark goal better.
- Must be runnable by different models through a clean interface (observe state -> choose action).

## Phase 1 (current): decide what game to build
Three Sonnet research agents research and debate the design. An Opus leader coordinates them.
Output: one agreed game spec in `discussion/decision.md`. No game code yet.

## Shared folders
- `brief.md` - this file (read-only for agents).
- `prompts/` - role prompts for each agent.
- `discussion/` - all working notes. Each agent writes only to its own files:
  - `discussion/round1-<agent>.md`, `discussion/round2-<agent>.md`, ...
  - Leader writes `discussion/directives.md` and `discussion/decision.md`.
