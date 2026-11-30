"""Acceptance gates G1-G5 (decision.md §4). Baselines only; run before any paid model run. Costs nothing.

  uv run python -m tradewinds.gates --seeds 0-39 [--workers 8] [--out runs/gates.json]

G1 Separation: paired 95% CIs of (greedy - random) and (cautious - greedy) exclude 0, and pooled over seeds
   sum(NW_cautious - NW_greedy) >= 0.15 * sum(NW_greedy - NW_random).
G2 Flip rate: >= 15% of greedy's decision points where greedy-on-observation and greedy-on-true-state choose
   different actions; the true state is env.true_observation() at the SAME decision point (true current prices).
G3 Seed screening (degenerate worlds only): drop a seed if max(NW_greedy, NW_cautious) - NW_random < 0.25 * starting
   gold, i.e. no scripted strategy makes money there (not greedy's bad luck); FAIL if > 20% are dropped.
G4 No dominant loop: per seed, share of cautious-greedy's realized trading profit earned on its top route
   (ordered port pair); PASS iff the median over seeds < 40%. Seeds at >= 40% are counted.
G5 Risk sanity: do-nothing ends below starting NW on every seed; cautious sinks on < 3% of seeds;
   greedy sinks on 5-25% of seeds.
G1, G4 and G5 are computed on the seeds kept by G3 (the benchmark seed set); G2 on all candidate seeds.
Exit code 0 only if every gate passes.
"""
from __future__ import annotations

import argparse
import importlib
import json
import pathlib
import statistics
from concurrent.futures import ProcessPoolExecutor

from .baselines import CautiousGreedyAgent, DoNothingAgent, GreedyAgent, RandomAgent
from .config import DEFAULT
from .runner import DEFAULT_ENGINE, MAX_STEPS, parse_seeds
from .score import paired

RANDOM_RUNS = 10


def _play(engine, seed, agent, hook=None):
    env = engine.Env(seed)
    obs = env.reset()
    for _ in range(MAX_STEPS):
        if env.done():
            break
        action = agent.act(obs)
        if hook:
            hook(env, obs, action)
        prev, obs = obs, env.step(action)
        if hook and hasattr(hook, "after"):
            hook.after(prev, action, obs)
    return env


class _FlipCounter:
    def __init__(self):
        self.g, self.n, self.flips = GreedyAgent(), 0, 0

    def __call__(self, env, obs, action):
        self.n += 1
        self.flips += self.g.act(env.true_observation()) != action


class _RouteProfit:
    """Realized profit per route (port of last purchase -> port of sale) for one agent's trajectory."""

    def __init__(self):
        self.origin, self.profit = {}, {}

    def __call__(self, env, obs, action):
        pass

    def after(self, prev, action, obs):
        if action.get("action") != "trade" or not (obs.get("last_action_result") or {}).get("ok", True):
            return
        port = (prev.get("location") or {}).get("at_port")
        here, cargo = prev.get("here_prices") or {}, prev.get("cargo") or {}
        for o in action.get("orders", []):
            g, q = o.get("good"), int(o.get("qty", 0))
            if o.get("side") == "buy":
                self.origin[g] = port
            elif g in here and g in cargo:
                route = f"{self.origin.get(g, '?')}->{port}"
                gain = (float(here[g]["bid"]) - float(cargo[g].get("avg_cost", 0))) * q
                self.profit[route] = self.profit.get(route, 0.0) + gain


def run_seed(args) -> dict:
    seed, engine_module = args
    engine = importlib.import_module(engine_module)
    rand = [_play(engine, seed, RandomAgent(seed, k)) for k in range(RANDOM_RUNS)]
    flips = _FlipCounter()
    greedy = _play(engine, seed, GreedyAgent(), flips)
    routes = _RouteProfit()
    cautious = _play(engine, seed, CautiousGreedyAgent(), routes)
    idle = _play(engine, seed, DoNothingAgent())
    return {"seed": seed, "random": statistics.fmean(e.net_worth() for e in rand),
            "greedy": greedy.net_worth(), "cautious": cautious.net_worth(), "donothing": idle.net_worth(),
            "greedy_sunk": bool(greedy.info().get("sunk")), "cautious_sunk": bool(cautious.info().get("sunk")),
            "flip_n": flips.n, "flips": flips.flips, "route_profit": routes.profit}


def evaluate(rows: list[dict], start=DEFAULT.start_gold) -> dict:
    by = {r["seed"]: r for r in rows}
    dropped = [s for s, r in by.items() if max(r["greedy"], r["cautious"]) - r["random"] < 0.25 * start]
    kept = sorted(set(by) - set(dropped))
    K = [by[s] for s in kept]
    col = lambda k: {s: by[s][k] for s in kept}  # noqa: E731
    gates = []

    gr, cg = paired(col("greedy"), col("random")), paired(col("cautious"), col("greedy"))
    num = sum(r["cautious"] - r["greedy"] for r in K)
    den = sum(r["greedy"] - r["random"] for r in K)
    margin = num / den if den else float("nan")
    gates.append(("G1 Separation", bool(K) and gr["ci"][0] > 0 and cg["ci"][0] > 0 and margin >= 0.15,
                  f"greedy-random CI=[{gr['ci'][0]:.0f},{gr['ci'][1]:.0f}]; cautious-greedy CI=[{cg['ci'][0]:.0f},"
                  f"{cg['ci'][1]:.0f}]; pooled margin={margin:.3f} (need >= 0.15)"))

    n = sum(r["flip_n"] for r in rows)
    rate = sum(r["flips"] for r in rows) / n if n else 0.0
    gates.append(("G2 Flip rate", rate >= 0.15, f"{rate:.1%} of {n} greedy decision points, true state at the same point (need >= 15%)"))

    frac = len(dropped) / len(by) if by else 1.0
    gates.append(("G3 Seed screening", frac <= 0.20,
                  f"dropped {len(dropped)}/{len(by)} degenerate worlds ({frac:.0%}, max 20%; else fix the generator)"))

    shares = []  # per seed: a route is an ordered port pair within that seed's map
    for r in K:
        total = sum(r["route_profit"].values())
        shares.append(max(r["route_profit"].values()) / total if total > 0 else 1.0)
    med = statistics.median(shares) if shares else 1.0
    gates.append(("G4 No dominant loop", med < 0.40,
                  f"median per-seed top-route share of cautious profit {med:.0%} (need < 40%); "
                  f"{sum(x >= 0.40 for x in shares)}/{len(shares)} seeds >= 40%"))

    idle_ok = all(r["donothing"] < start for r in K)
    cs = statistics.fmean(r["cautious_sunk"] for r in K) if K else 1.0
    gs = statistics.fmean(r["greedy_sunk"] for r in K) if K else 0.0
    gates.append(("G5 Risk sanity", idle_ok and cs < 0.03 and 0.05 <= gs <= 0.25,
                  f"do-nothing below start on all seeds: {idle_ok}; cautious sink {cs:.0%} (< 3%"
                  + (", else TRIGGER tow rule" if cs >= 0.03 else "") + f"); greedy sink {gs:.0%} (5-25%)"))

    means = {k: statistics.fmean(r[k] for r in K) if K else float("nan")
             for k in ("random", "greedy", "cautious", "donothing")}
    return {"pass": all(g[1] for g in gates), "gates": [{"gate": g, "pass": p, "detail": d} for g, p, d in gates],
            "kept_seeds": kept, "dropped_seeds": sorted(dropped), "mean_nw": means}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tradewinds.gates")
    ap.add_argument("--seeds", default="0-39")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--out", default="runs/gates.json")
    ap.add_argument("--engine-module", default=DEFAULT_ENGINE, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    jobs = [(s, a.engine_module) for s in parse_seeds(a.seeds)]
    if a.workers > 1:
        with ProcessPoolExecutor(a.workers) as ex:
            rows = list(ex.map(run_seed, jobs))
    else:
        rows = [run_seed(j) for j in jobs]
    res = evaluate(rows)
    for g in res["gates"]:
        print(f"{'PASS' if g['pass'] else 'FAIL'}  {g['gate']:<20} {g['detail']}")
    m = res["mean_nw"]
    print(f"mean NW on kept seeds: random {m['random']:.0f}, greedy {m['greedy']:.0f}, "
          f"cautious {m['cautious']:.0f}, do-nothing {m['donothing']:.0f}")
    print("ALL GATES PASS" if res["pass"] else "GATES FAIL: tune numbers in config.py (never add mechanics)")
    p = pathlib.Path(a.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({**res, "rows": rows}, indent=1, sort_keys=True))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
