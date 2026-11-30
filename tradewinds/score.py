"""Scoring (decision.md §4).

Primary (decision §6 trigger 2 fired; leader ruling): pooled denominator,
  S_seed = (NW_model - NW_random) / mean_over_kept_seeds(NW_greedy - NW_random), NW_random = mean of the random runs.
The per-seed-denominator IQM is a secondary column (S_perseed_iqm); --per-seed swaps the two.
Aggregate: IQM over seeds with a 95% seed-bootstrap CI. Model vs model: paired per-seed differences, bootstrap CI,
P(A>B) over resamples; claim "A > B" only if >= 0.95.
Secondary (never blended): survival, max drawdown, invalid-action rate, parse failures, tokens per decision,
decisions per run, harness failures, and the pooled-denominator log score (robustness column).

  uv run python -m tradewinds.score --runs runs/ [--seeds 0-29] [--compare A B] [--per-seed]
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import random
import statistics

from .config import DEFAULT

B = 2000            # bootstrap resamples
LOG_FLOOR = 200.0   # 20% of starting gold: floor for the log score
BOOT_SEED = 12345   # fixed so reported CIs are reproducible


def iqm(xs):
    xs = sorted(xs)
    n = len(xs)
    if n == 0:
        return float("nan")
    lo, hi = n // 4, n - n // 4
    mid = xs[lo:hi] or xs
    return sum(mid) / len(mid)


def bootstrap(xs, stat=iqm, b=B, seed=BOOT_SEED):
    """-> (point, lo95, hi95, resampled stats)"""
    r = random.Random(seed)
    n = len(xs)
    reps = sorted(stat([xs[r.randrange(n)] for _ in range(n)]) for _ in range(b)) if n else []
    if not reps:
        return float("nan"), float("nan"), float("nan"), []
    return stat(xs), reps[int(0.025 * b)], reps[int(0.975 * b) - 1], reps


def paired(a: dict, b: dict, stat=statistics.fmean):
    """Paired comparison over common seeds of per-seed values a, b."""
    seeds = sorted(set(a) & set(b))
    d = [a[s] - b[s] for s in seeds]
    point, lo, hi, reps = bootstrap(d, stat)
    p = sum(x > 0 for x in reps) / len(reps) if reps else float("nan")
    return {"n": len(seeds), "mean_diff": point, "ci": (lo, hi), "p_a_gt_b": p, "claim": p >= 0.95,
            "seeds_a_better": sum(x > 0 for x in d) / len(d) if d else float("nan")}


def normalized(nw: dict, rand: dict, greedy: dict, pooled: bool = True) -> dict:
    """S per seed. pooled (primary): one denominator, mean over ALL kept seeds of NW_greedy - NW_random, so a model's
    harness-failure exclusions cannot change it. pooled=False: the per-seed denominator (robustness view)."""
    seeds = sorted(set(nw) & set(rand) & set(greedy))
    if pooled:
        den = statistics.fmean(greedy[s] - rand[s] for s in sorted(set(rand) & set(greedy)))
        return {s: (nw[s] - rand[s]) / den for s in seeds}
    return {s: (nw[s] - rand[s]) / (greedy[s] - rand[s]) for s in seeds if greedy[s] != rand[s]}


def log_score(nw: dict, rand: dict, greedy: dict) -> dict:
    w = lambda x: math.log(max(x, LOG_FLOOR))  # noqa: E731
    seeds = sorted(set(nw) & set(rand) & set(greedy))
    den = statistics.fmean(w(greedy[s]) - w(rand[s]) for s in seeds)
    return {s: (w(nw[s]) - w(rand[s])) / den for s in seeds}


# ------------------------------------------------------------------ logs
def read_log(path) -> dict:
    lines = [json.loads(x) for x in pathlib.Path(path).read_text().splitlines() if x.strip()]
    steps = [x for x in lines if x.get("type") == "step"]
    final = next(x for x in lines if x.get("type") == "final")
    nws = [DEFAULT.start_gold] + [s["nw"] for s in steps if "nw" in s]
    peak, dd = nws[0], 0.0
    for v in nws:
        peak = max(peak, v)
        dd = max(dd, (peak - v) / peak if peak > 0 else 0.0)
    info, usage = final.get("info", {}), final.get("usage", {})
    dec = max(1, len(steps))
    return {"config_hash": lines[0].get("config_hash"), "engine_version": lines[0].get("engine_version"),
            "nw": final["net_worth"], "sunk": bool(info.get("sunk")), "harness_failure": info.get("harness_failure"),
            "invalid_rate": info.get("invalid_actions", 0) / dec, "decisions": len(steps), "max_drawdown": dd,
            "parse_failures": usage.get("parse_failures", 0),
            "tokens_per_decision": (usage.get("input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
                                    + usage.get("cache_creation_input_tokens", 0) + usage.get("output_tokens", 0)) / dec,
            "output_tokens_per_decision": usage.get("output_tokens", 0) / dec}


def load_runs(root, seeds=None) -> dict:
    """-> {agent_dir: {seed: record}}; random-r* dirs are merged into 'random' with NW = mean over runs."""
    out, rand = {}, {}
    for d in sorted(p for p in pathlib.Path(root).iterdir() if p.is_dir()):
        for f in sorted(d.glob("*.jsonl")):
            seed = int(f.stem)
            if seeds is not None and seed not in seeds:
                continue
            rec = read_log(f)
            if d.name.startswith("random-r"):
                rand.setdefault(seed, []).append(rec)
            else:
                out.setdefault(d.name, {})[seed] = rec
    versions = {(r["engine_version"], r["config_hash"]) for recs in [*out.values(), *rand.values()]
                for r in (recs.values() if isinstance(recs, dict) else recs)}
    if len(versions) > 1:
        raise SystemExit(f"refusing to score runs from different engine versions / configs: {sorted(versions)}. "
                         "Re-run the stale agents (baselines included) on the current config.")
    if rand:
        out["random"] = {s: {**rs[0], "nw": statistics.fmean(r["nw"] for r in rs), "runs": len(rs)}
                         for s, rs in rand.items()}
    return out


def _scorable(runs: dict) -> dict:
    """{agent: {seed: NW}} without harness-failure runs (decision §2: reported separately, never a game loss)."""
    return {a: {s: r["nw"] for s, r in recs.items() if not r.get("harness_failure")} for a, recs in runs.items()}


def report(runs: dict, pooled: bool = True) -> list[dict]:
    if "random" not in runs or "greedy" not in runs:
        raise SystemExit("need runs/random-r*/ and runs/greedy/ (run the baselines first)")
    nw = _scorable(runs)
    rows = []
    for a, recs in sorted(runs.items()):
        S = normalized(nw[a], nw["random"], nw["greedy"], pooled)
        point, lo, hi, _ = bootstrap(list(S.values()))
        L = log_score(nw[a], nw["random"], nw["greedy"])
        P = normalized(nw[a], nw["random"], nw["greedy"], pooled=not pooled)  # the other denominator, secondary
        vals = list(recs.values())
        rows.append({"agent": a, "seeds": len(S), "S_iqm": point, "S_ci": (lo, hi),
                     "S_mean": statistics.fmean(S.values()) if S else float("nan"),
                     ("S_perseed_iqm" if pooled else "S_pooled_iqm"): iqm(list(P.values())),
                     "log_score": statistics.fmean(L.values()) if L else float("nan"),
                     "survival": 1 - statistics.fmean(r["sunk"] for r in vals),
                     "max_drawdown": statistics.fmean(r["max_drawdown"] for r in vals),
                     "invalid_rate": statistics.fmean(r["invalid_rate"] for r in vals),
                     "parse_failures": sum(r["parse_failures"] for r in vals),
                     "harness_failures": sum(bool(r["harness_failure"]) for r in vals),
                     "decisions": statistics.fmean(r["decisions"] for r in vals),
                     "tok_per_dec": statistics.fmean(r["tokens_per_decision"] for r in vals)})
    return sorted(rows, key=lambda r: -r["S_iqm"] if r["S_iqm"] == r["S_iqm"] else 1e9)


def _fmt(rows):
    cols = ["agent", "seeds", "S_iqm", "S_ci", "S_mean", next(k for k in rows[0] if k.endswith("d_iqm")), "log_score", "survival", "max_drawdown", "invalid_rate",
            "parse_failures", "harness_failures", "decisions", "tok_per_dec"]
    f = lambda v: (f"[{v[0]:.2f},{v[1]:.2f}]" if isinstance(v, tuple) else f"{v:.3f}" if isinstance(v, float)  # noqa: E731
                   else str(v))
    table = [cols] + [[f(r[c]) for c in cols] for r in rows]
    w = [max(len(row[i]) for row in table) for i in range(len(cols))]
    return "\n".join("  ".join(x.ljust(w[i]) for i, x in enumerate(row)) for row in table)


def main(argv=None):
    from .runner import parse_seeds
    ap = argparse.ArgumentParser(prog="tradewinds.score")
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--seeds", default=None, help="subset of the G3-kept seeds (default: all kept seeds)")
    ap.add_argument("--gates", default="runs/gates.json", help="gates output; its kept_seeds define the seed set")
    ap.add_argument("--per-seed", action="store_true", help="per-seed denominator instead of the pooled primary")
    ap.add_argument("--compare", nargs=2, metavar=("A", "B"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        kept = set(json.loads(pathlib.Path(a.gates).read_text())["kept_seeds"])
    except (OSError, KeyError, ValueError):
        raise SystemExit(f"no kept_seeds in {a.gates}: run `python -m tradewinds.gates` first (G3 seed screening)")
    seeds = set(parse_seeds(a.seeds)) if a.seeds else kept
    if seeds - kept:
        raise SystemExit(f"seeds {sorted(seeds - kept)} were dropped by G3 screening and cannot be scored")
    runs = load_runs(a.runs, seeds)
    if a.compare:
        nw = _scorable(runs)
        sa = normalized(nw[a.compare[0]], nw["random"], nw["greedy"], not a.per_seed)
        sb = normalized(nw[a.compare[1]], nw["random"], nw["greedy"], not a.per_seed)
        res = paired(sa, sb)
        print(json.dumps(res) if a.json else
              f"{a.compare[0]} - {a.compare[1]}: mean dS={res['mean_diff']:.3f} CI=[{res['ci'][0]:.3f},"
              f"{res['ci'][1]:.3f}] P(A>B)={res['p_a_gt_b']:.3f} n={res['n']} -> "
              + ("claim A > B" if res["claim"] else "no claim (tie at 95%)"))
        return 0
    rows = report(runs, not a.per_seed)
    print(json.dumps(rows) if a.json else _fmt(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
