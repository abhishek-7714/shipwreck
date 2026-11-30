# Trade Winds v1: build plan

Spec: `discussion/decision.md` (the source of truth). This file adds the **interface contract** so that two builders can
work in parallel, plus the step-by-step tasks and verification checkpoints.

## Team
| Agent | Role | Owns (writes only these) |
|---|---|---|
| researcher-1 (R1) | **Builder A: game engine** | `tradewinds/{config,rng,worldgen,economy,weather,actors,events,encounter,engine,observe}.py`, `tradewinds/rules.md` |
| researcher-2 (R2) | **Builder B: harness and evaluation** | `tradewinds/{baselines,runner,score,gates}.py`, `tradewinds/agents/*`, `pyproject.toml` |
| researcher-3 (R3) | **Verifier** | `tests/*`, `build/verify-log.md` |
| leader | Assigns steps, resolves contract disputes | `build/PLAN.md` |

Do not edit another agent's files. If you need a change there, message the owner (cc the leader).

## Toolchain
- Project root: the repo root. Python 3.12 via uv: `uv venv --python 3.12 && uv pip install -e .`
  (R2 creates `pyproject.toml` in step B0, **first**).
- Run: `uv run python -m tradewinds.runner ...`. Test: `uv run python -m unittest discover -s tests -v`.
- **The engine is stdlib-only** (no numpy). Dependencies only in `agents/`: `anthropic` (required), `openai` (optional extra).

## Interface contract (frozen; changes need leader approval)

### Env API (`tradewinds/engine.py`)
```python
ENGINE_VERSION = "tw-1.0"
class Env:
    def __init__(self, seed: int, config: Config | None = None): ...
    def reset(self) -> dict                    # first observation (dict, JSON-serializable)
    def step(self, action: dict) -> dict       # applies action, advances to next decision point, returns observation
    def done(self) -> bool
    def net_worth(self) -> float               # decision §4 formula; valid at any time; final when done
    def true_observation(self) -> dict         # same as the current obs but known_prices = true current quotes, age 0, all ports (for the G2 flip proxy)
    def exogenous_log(self) -> list[dict]      # world-only timeline: base prices, weather, events, rival sales, patrol zones; must be identical for any policy on the same seed
    def info(self) -> dict                     # {"day", "sunk": bool, "bankrupt": bool, "invalid_actions": int, "decisions": int}
```
- Observations and actions are plain dicts that match decision.md §2. Field names in the decision example JSON are binding.
- `obs["legal_actions"]` is a dict: `{"trade": {"buy": [goods], "sell": [goods]}, "sail": [ports], "divert": [ports],
  "buy_info": [ports], "repair": max_hull_points, "upgrade": bool, "wait": true, "respond": ["fight","flee","pay"], "continue": bool}`.
  Only the keys that are currently legal are present.
- Invalid action: not executed, costs 1 day, `last_action_result = {"ok": false, "msg": "..."}`. step() never raises on bad agent input.
- Time: integer half-day ticks internally. `obs["day"]` is a float (e.g. 63.5). Horizon is 150 days.
- Encounter observation: `obs["encounter"] = {"patrol_id", "p_win", "p_flee", "toll", "fight_loss": {"hull": -40, "cargo_frac": 0.5}}`.
- `obs["ref_prices"]` = the per-seed reference price for each good (it is public; liquidation uses 0.8 ×).
- **Rulings (leader, after V0):** `continue` = `{"action":"continue"}`. `legal_actions` is the dict above (the decision
  example was illustrative). **A single roll can sink the ship only if the preceding observation flagged it:**
  `encounter.fight_loss.sinks = true` when hull ≤ 40; storm damage floors at hull 1 unless hull was ≤ 20 when the agent chose
  sail/continue/divert (`ship.storm_can_sink = true`). All other single-roll losses are capped at 25% of NW. Tests are
  counted separately from the ~2k LOC budget.

### RNG (`tradewinds/rng.py`)
`u(seed, stream, *keys) -> float in [0,1)` and `rng(seed, stream, *keys) -> random.Random`, derived from
`hashlib.blake2b(repr((seed, stream, *keys)))`. No module-level RNG anywhere. No reading of time or os.environ in the engine.

### Agent API (`tradewinds/agents/base.py`, owned by R2)
```python
class Agent:
    name: str
    def act(self, obs: dict) -> dict          # returns an action dict
    def usage(self) -> dict                    # tokens etc.; {} for baselines
```

### Log format (`runs/<agent>/<seed>.jsonl`, owned by R2)
Line 1: `{"type":"header","seed","engine_version","agent","config_hash"}`. Then for each step:
`{"type":"step","i","obs_hash","action","result_ok"}`. Last line: `{"type":"final","net_worth","info","usage"}`.
`obs_hash` = sha256 of `json.dumps(obs, sort_keys=True)`.

---

## Steps

Each step ends with a message to the **verifier and the leader**: `cmux agent message surface:1000000021 --from <you> "STEP <id> done: <files>, how to run"`
(also send it to the leader at surface:1000000018). The verifier checks it and replies PASS or FAIL with specifics. On a FAIL you fix it before moving on,
unless the verifier marks the failure non-blocking.

### Builder A: engine (R1)
- **A1 Foundations:** `config.py` (all *(tune)* numbers in one dataclass), `rng.py`, `worldgen.py` (10 ports, connected
  graph with degree 2–4, edges 2–6 days, 3 zones, 5 goods, each port produces 2 and demands 2, base prices ±30%, ref prices, names from a pool).
  Check: `python -c "from tradewinds.worldgen import generate; print(generate(7))"` is deterministic and connected.
- **A2 Exogenous world:** `weather.py` (per-zone Markov chain and a 70%-accurate 2-day forecast), `events.py` (4 types, schedule),
  `actors.py` (2 rivals on itineraries from world-only prices; 3 patrols), `economy.py` (two-layer price: exogenous
  base table precomputed at reset; player impact −1.5%/10 units with a 5-day half-life; 8% spread; seasonal drift).
  Check: `exogenous_log` can be built for a seed without any agent.
- **A3 Engine and observation:** `encounter.py`, `engine.py` (`Env` per the contract: voyages, interrupts, divert, encounters, wages,
  repair, upgrade, buy_info, sinking, bankruptcy, horizon, invalid-action handling, legal_actions), `observe.py` (bounded JSON,
  ≤1.5k tokens ≈ 6,000 chars), `rules.md` (the rules prompt for LLMs, ~2.5k tokens, covering every number a player needs).
  Check: a scripted 20-step session from the CLI runs to completion.

### Builder B: harness and evaluation (R2)
Start immediately against the contract. Use a throwaway stub Env until A3 lands, then switch to the real one.
- **B0 Project:** `pyproject.toml` (package `tradewinds`, Python ≥3.10, dependency `anthropic`, optional extra `openai`), empty
  `tradewinds/__init__.py`, `tradewinds/agents/__init__.py`. Tell R1 and R3 the venv is ready. **Do this first.**
- **B1 Baselines:** `baselines.py` with `RandomAgent(seed, run_idx)` (uniform over legal_actions, own keyed RNG),
  `GreedyAgent`, `CautiousGreedyAgent`, `DoNothingAgent`, exactly as defined in decision.md §4 (including cautious-greedy's
  buy_info rule). They read **only** the observation dict.
- **B2 Runner:** `runner.py` CLI: `--agent {random,greedy,cautious,donothing,anthropic:<model>,openai:<model>} --seeds 0-9
  --out runs/ --workers N`. Writes the JSONL log. `replay(path) -> (ok, final_nw)` re-executes the logged actions and checks the hashes.
- **B3 LLM adapters:** `agents/anthropic_agent.py` using the official `anthropic` SDK. Rules go in `system` with
  `cache_control: {"type":"ephemeral"}`. One tool `act` with `strict: true` and an input_schema that is the discriminated action union.
  **`tool_choice: {"type":"auto"}`**, because forced `any`/`tool` returns a 400 on claude-opus-5-5 and claude-sonnet-5-5; the instruction
  in the user turn says to call `act`. Adaptive thinking (do not send a disabled thinking config), `output_config.effort`
  configurable and recorded in the header. Check `stop_reason` before reading content (`refusal` → counts as a parse failure, logged
  with stop_details). **Do NOT enable server-side `fallbacks`**, because a silent model switch would corrupt the benchmark. No conversation history:
  every call = system + one user message (obs JSON, including notes). Retry policy per decision §2 (1 retry with the error, then wait 1;
  5 consecutive failures → `harness_failure`; transport errors are retried with backoff and cost no game time). Record usage:
  `input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens`.
  `agents/openai_agent.py`: same contract via the `openai` SDK (optional import). No live API calls in tests. Provide a `--dry-run`
  fake client.
- **B4 Score and gates:** `score.py` (per-seed S, IQM, paired bootstrap CI, P(A>B), pooled-log secondary) and `gates.py`
  (G1–G5 exactly as in decision §4, including R2's pooled-margin G1 form; G2 via `true_observation()`; prints a PASS/FAIL table).
  CLI: `uv run python -m tradewinds.gates --seeds 0-39`.

### Verifier (R3)
- **V0 now:** write the tests against the contract before the code exists: `tests/test_determinism.py` (same seed + same action
  list → same obs hashes), `tests/test_crn.py` (random vs greedy on the same seed → identical `exogenous_log`),
  `tests/test_replay.py` (run → log → replay → same NW), `tests/test_fuzz.py` (random agent on 200 seeds: no exception, gold,
  cargo and hull never negative, episode ends by day 150, obs ≤ 6,000 chars). Keep `build/verify-log.md` with one line per check.
- **V-A1 / V-A2 / V-A3 / V-B1 / V-B2 / V-B3 / V-B4:** when a builder reports a step, review the diff against decision.md and the
  contract, run the relevant tests, and reply PASS or FAIL with file:line specifics. Things to check in particular: no
  action-dependent draws in exogenous streams; the 25% single-roll loss cap; liquidation formula; baselines read only obs;
  no forced tool_choice; no fallbacks; and that the LOC total stays ≈2k (report `wc -l`).
- **V-final:** full test suite, `gates.py` on 40 seeds, and a 1-seed dry-run of the Anthropic adapter. Write a summary at the end of
  `build/verify-log.md` and message the leader.

## Rules
- Gate failures are fixed by changing numbers in `config.py`, never by adding mechanics (decision §6).
- No paid API calls during the build. A live smoke run happens only after V-final and only with the user's OK.
- Keep messages short: "STEP X done / PASS / FAIL: <specifics>".
