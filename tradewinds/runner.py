"""Run agents on seeds, write JSONL logs, replay logs (build/PLAN.md contract).

  uv run python -m tradewinds.runner --agent cautious --seeds 0-9 --out runs/ --workers 4
  uv run python -m tradewinds.runner --agent random --repeats 10 --seeds 0-39
  uv run python -m tradewinds.runner --agent anthropic:claude-sonnet-5-5 --seeds 0-2 --dry-run
  uv run python -m tradewinds.runner --replay runs/cautious/0.jsonl
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import time
import pathlib
import sys
from concurrent.futures import ProcessPoolExecutor

MAX_STEPS = 5000
DEFAULT_ENGINE = "tradewinds.engine"


from .errors import HarnessFailure  # noqa: E402  (shared class; see errors.py)


def obs_hash(obs: dict) -> str:
    return hashlib.sha256(json.dumps(obs, sort_keys=True).encode()).hexdigest()


def parse_seeds(spec: str) -> list[int]:
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b) + 1)) if b else [int(a)]
    return out


def make_agent(spec: str, seed: int, run_idx: int = 0, dry_run: bool = False, effort: str | None = None):
    from . import baselines
    if spec in ("random", "greedy", "cautious", "donothing"):
        return baselines.make(spec, seed, run_idx)
    provider, _, model = spec.partition(":")
    if provider == "anthropic":
        from .agents.anthropic_agent import AnthropicAgent
        return AnthropicAgent(model, effort=effort, dry_run=dry_run)
    if provider == "openai":
        from .agents.openai_agent import OpenAIAgent
        return OpenAIAgent(model, effort=effort, dry_run=dry_run)
    raise ValueError(f"unknown agent {spec!r}")


def agent_dir(spec: str, run_idx: int) -> str:
    base = spec.replace(":", "_").replace("/", "_")
    return f"{base}-r{run_idx}" if spec == "random" else base


def run_episode(agent, seed: int, out_path=None, engine_module: str = DEFAULT_ENGINE, live: str | None = None) -> dict:
    """Play one episode, optionally writing the JSONL log. Returns the final record."""
    engine = importlib.import_module(engine_module)
    env = engine.Env(seed)
    obs = env.reset()
    header = {"type": "header", "seed": seed, "engine_version": engine.ENGINE_VERSION, "agent": agent.name,
              "config_hash": getattr(getattr(env, "config", None), "hash", lambda: "default")()}
    header.update(getattr(agent, "header", lambda: {})())
    header["started_at"] = time.time()  # wall clock is logged only; it never reaches the engine or the observation
    lines, failure, i, t_game = [header], None, 0, time.monotonic()
    while not env.done():
        if i >= MAX_STEPS:
            failure = f"engine did not terminate after {MAX_STEPS} steps"
            break
        t0 = time.monotonic()
        try:
            action = agent.act(obs)
        except HarnessFailure as e:
            failure = str(e)
            break
        obs = env.step(action)
        step = {"type": "step", "i": i, "obs_hash": obs_hash(obs), "action": action,
                "result_ok": bool((obs.get("last_action_result") or {}).get("ok", True)),
                "nw": env.net_worth(),  # extra field (not in the contract): for the max-drawdown metric
                "secs": round(time.monotonic() - t0, 2)}  # agent decision time
        meta = getattr(agent, "last_meta", None)
        if meta:
            step["meta"] = meta
        lines.append(step)
        if live:  # one line per decision, for watching a run in a terminal
            brief = {k: v for k, v in action.items() if k != "notes"}
            print(f"{live} day {obs['day']:5.1f}  gold {obs['gold']:>7.0f}  NW {step['nw']:>7.0f}  "
                  f"{json.dumps(brief)[:70]}" + ("" if step["result_ok"] else "  [INVALID]"), flush=True)
        i += 1
    info = dict(env.info())
    info["harness_failure"] = failure
    final = {"type": "final", "net_worth": env.net_worth(), "info": info, "usage": agent.usage(),
             "wall_secs": round(time.monotonic() - t_game, 1)}
    lines.append(final)
    if out_path is not None:
        p = pathlib.Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in lines))
    return {"seed": seed, "agent": agent.name, **final}


def replay(path, engine_module: str = DEFAULT_ENGINE):
    """Re-execute a log's actions. ok = engine version matches and every obs hash and the final NW match."""
    engine = importlib.import_module(engine_module)
    lines = [json.loads(x) for x in pathlib.Path(path).read_text().splitlines() if x.strip()]
    header, steps = lines[0], [x for x in lines if x.get("type") == "step"]
    final = next((x for x in lines if x.get("type") == "final"), None)
    if header.get("type") != "header" or header.get("engine_version") != engine.ENGINE_VERSION:
        return False, None
    env = engine.Env(header["seed"])
    env.reset()
    ok = True
    for s in steps:
        if obs_hash(env.step(s["action"])) != s["obs_hash"]:
            ok = False
            break
    nw = env.net_worth()
    if final is not None and final.get("net_worth") != nw:
        ok = False
    return ok, nw


def _job(args):
    spec, seed, run_idx, out, dry_run, effort, engine_module, *rest = args
    agent = make_agent(spec, seed, run_idx, dry_run, effort)
    path = pathlib.Path(out) / agent_dir(spec, run_idx) / f"{seed}.jsonl"
    rec = run_episode(agent, seed, path, engine_module, live=f"[{spec.split(':')[-1]}]" if rest and rest[0] else None)
    return {"spec": spec, "run_idx": run_idx, "seed": seed, "net_worth": rec["net_worth"], "info": rec["info"]}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tradewinds.runner")
    ap.add_argument("--agent", help="random|greedy|cautious|donothing|anthropic:<model>|openai:<model>")
    ap.add_argument("--seeds", default="0-9")
    ap.add_argument("--repeats", type=int, default=1, help="runs per seed (random baseline uses 10)")
    ap.add_argument("--out", default="runs")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true", help="LLM agents use a fake client; no API calls")
    ap.add_argument("--effort", default=None, help="effort level, required for anthropic:* (output_config.effort) and openai:* (reasoning_effort, or none) agents; recorded in the log header")
    ap.add_argument("--engine-module", default=DEFAULT_ENGINE, help=argparse.SUPPRESS)
    ap.add_argument("--replay", help="replay a JSONL log and verify it")
    ap.add_argument("--live", action="store_true", help="print one line per decision while playing")
    a = ap.parse_args(argv)
    if a.replay:
        ok, nw = replay(a.replay, a.engine_module)
        print(json.dumps({"ok": ok, "net_worth": nw}))
        return 0 if ok else 1
    if not a.agent:
        ap.error("--agent is required")
    jobs = [(a.agent, s, r, a.out, a.dry_run, a.effort, a.engine_module, a.live)
            for s in parse_seeds(a.seeds) for r in range(a.repeats)]
    if a.workers > 1:
        with ProcessPoolExecutor(a.workers) as ex:
            results = list(ex.map(_job, jobs))
    else:
        results = [_job(j) for j in jobs]
    for r in results:
        print(json.dumps(r, sort_keys=True))
    if ":" in a.agent and not a.dry_run:  # live model run: refresh the leaderboard graph + README table
        from .report import generate
        try:
            s = generate(a.out)
            if s:
                print(f"leaderboard updated: results/leaderboard.svg ({len(s['rows'])} players)")
        except Exception as e:  # a report problem must never lose a finished run
            print(f"leaderboard not updated: {type(e).__name__}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
