"""Leaderboard report: read run logs, score them against the scripted baselines on the same seeds, and write
results/leaderboard.svg (+ .json) and the README table. Runs automatically after every `tradewinds.runner` run;
can also be run by hand: `python -m tradewinds.report --runs runs/smoke`.

Score per run: S = (NW - NW_random[seed]) / D, with D = mean over the scored seeds of (NW_greedy - NW_random)
(the pooled primary from decision.md §4). A model's score is the mean S over the seeds it played.
Harness-failure runs are excluded from S and counted separately."""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import statistics
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parent.parent
BASELINES = {"greedy (scripted)": "greedy", "careful (scripted)": "cautious"}
README_START, README_END = "<!-- leaderboard:start -->", "<!-- leaderboard:end -->"


def _baselines(seed: int, cache: dict) -> dict:
    from .baselines import make
    from .engine import Env
    key = f"{seed}|{Env(seed).config.hash()}"
    if key not in cache:
        def play(name, r=0):
            e = Env(seed)
            o, a = e.reset(), make(name, seed, r)
            while not e.done():
                o = e.step(a.act(o))
            return e.net_worth()
        cache[key] = {"random": statistics.mean(play("random", r) for r in range(10)),
                      "greedy": play("greedy"), "cautious": play("cautious")}
    return cache[key]


def collect(runs_dir: pathlib.Path) -> list[dict]:
    runs = []
    for p in sorted(runs_dir.rglob("*.jsonl")):
        lines = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
        head = lines[0]
        final = next((x for x in lines if x.get("type") == "final"), None)
        if head.get("type") != "header" or final is None:
            continue
        runs.append({"model": head.get("model") or head["agent"].split(":", 1)[-1], "agent": head["agent"],
                     "effort": head.get("effort"), "seed": head["seed"], "nw": final["net_worth"],
                     "info": final["info"]})
    return runs


def summarize(runs: list[dict], cache: dict) -> dict:
    ok = [r for r in runs if not r["info"].get("harness_failure")]
    seeds = sorted({r["seed"] for r in ok})
    if not seeds:
        return {"seeds": [], "rows": [], "harness_failures": len(runs)}
    base = {s: _baselines(s, cache) for s in seeds}
    d = statistics.mean(base[s]["greedy"] - base[s]["random"] for s in seeds)
    score = lambda nw, s: (nw - base[s]["random"]) / d  # noqa: E731
    rows = []
    for model in sorted({r["model"] for r in ok}):
        mine = [r for r in ok if r["model"] == model]
        bankrupt = [r for r in mine if r["info"].get("bankrupt")]
        sunk = [r for r in mine if r["info"].get("sunk")]
        note = ("bankrupt day %g" % bankrupt[0]["info"]["day"]) if len(mine) == 1 and bankrupt else \
               ("sank day %g" % sunk[0]["info"]["day"]) if len(mine) == 1 and sunk else \
               (f"{len(bankrupt)} bankrupt, {len(sunk)} sunk" if bankrupt or sunk else "")
        rows.append({"name": model, "kind": "model", "agent": mine[0]["agent"], "effort": mine[0]["effort"],
                     "n": len(mine), "S": statistics.mean(score(r["nw"], r["seed"]) for r in mine),
                     "nw": statistics.mean(r["nw"] for r in mine), "note": note,
                     "harness_failures": sum(1 for r in runs if r["model"] == model) - len(mine)})
    for label, key in BASELINES.items():
        rows.append({"name": label, "kind": "baseline", "n": len(seeds), "note": "",
                     "S": statistics.mean(score(base[s][key], s) for s in seeds),
                     "nw": statistics.mean(base[s][key] for s in seeds)})
    rows.sort(key=lambda r: r["S"], reverse=True)
    return {"seeds": seeds, "rows": rows, "harness_failures": len(runs) - len(ok),
            "random_nw": statistics.mean(base[s]["random"] for s in seeds)}


def svg(summary: dict) -> str:
    rows, seeds = summary["rows"], summary["seeds"]
    W, LEFT, RIGHT, TOP, ROW, BAR = 760, 210, 150, 104, 34, 16
    plot_w, H = W - LEFT - RIGHT, TOP + ROW * len(rows) + 40
    lo = min(0.0, min(r["S"] for r in rows))
    hi = max(1.25, max(r["S"] for r in rows) * 1.08)
    x = lambda v: LEFT + (v - lo) / (hi - lo) * plot_w  # noqa: E731
    seed_txt = f"seed {seeds[0]}" if len(seeds) == 1 else f"{len(seeds)} seeds"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W + 32}" height="{H + 24}" viewBox="0 0 {W + 32} {H + 24}" '
           f'role="img" aria-labelledby="t d" font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
           f'<title id="t">Shipwreck leaderboard</title><desc id="d">Score S per player on {seed_txt}; random = 0, '
           f'greedy = 1. ' + "; ".join(f'{escape(r["name"])} {r["S"]:.2f}' for r in rows) + '</desc>',
           '<style>:root{--bg:#ffffff;--fg:#191919;--fg2:#666;--grid:#e8e8e8;--model:#257de0;--base:#8a8a8a}'
           '@media (prefers-color-scheme: dark){:root{--bg:#0d1117;--fg:#efefef;--fg2:#9c9c9c;--grid:#262c33;--model:#338ced;--base:#8a8a8a}}'
           'text{fill:var(--fg)} .s{fill:var(--fg2)} .g{stroke:var(--grid)} .r{stroke:var(--fg2)}</style>',
           f'<rect width="{W + 32}" height="{H + 24}" rx="8" fill="var(--bg)"/><g transform="translate(16,12)">',
           f'<text x="0" y="22" font-size="17" font-weight="600">Shipwreck leaderboard</text>',
           f'<text class="s" x="0" y="42" font-size="12.5">Score S on {seed_txt} · random = 0, greedy = 1 · '
           f'updated {datetime.date.today().isoformat()}</text>',
           f'<rect x="0" y="56" width="12" height="12" rx="3" fill="var(--model)"/>'
           f'<text x="18" y="66" font-size="12">AI model</text>'
           f'<rect x="96" y="56" width="12" height="12" rx="3" fill="var(--base)"/>'
           f'<text x="114" y="66" font-size="12">Scripted baseline</text>']
    step = 0.5 if hi - lo <= 3 else 1.0
    v = step * int(lo / step)
    while v <= hi + 1e-9:  # recessive grid
        out.append(f'<line class="g" x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{TOP - 8}" y2="{H - 34}" stroke-width="1"/>'
                   f'<text class="s" x="{x(v):.1f}" y="{H - 18}" font-size="11" text-anchor="middle">{v:g}</text>')
        v += step
    for ref, lab in ((0.0, "random"), (1.0, "greedy")):
        out.append(f'<line class="r" x1="{x(ref):.1f}" x2="{x(ref):.1f}" y1="{TOP - 8}" y2="{H - 34}" '
                   f'stroke-width="1.5" stroke-dasharray="4 3"/>'
                   f'<text class="s" x="{x(ref):.1f}" y="{TOP - 14}" font-size="11" text-anchor="middle">{lab}</text>')
    for i, r in enumerate(rows):
        cy = TOP + i * ROW + ROW / 2
        x0, x1 = x(0.0), x(r["S"])
        fill = "var(--model)" if r["kind"] == "model" else "var(--base)"
        left, right = min(x0, x1), max(x0, x1)
        w, rad = max(right - left, 0.0), min(4.0, max(right - left, 0.0) / 2)
        if w > 0:  # rounded data-end, square at the zero baseline
            if x1 >= x0:
                d = (f"M{left:.1f},{cy - BAR / 2} H{right - rad:.1f} Q{right:.1f},{cy - BAR / 2} {right:.1f},{cy - BAR / 2 + rad} "
                     f"V{cy + BAR / 2 - rad} Q{right:.1f},{cy + BAR / 2} {right - rad:.1f},{cy + BAR / 2} H{left:.1f} Z")
            else:
                d = (f"M{right:.1f},{cy - BAR / 2} H{left + rad:.1f} Q{left:.1f},{cy - BAR / 2} {left:.1f},{cy - BAR / 2 + rad} "
                     f"V{cy + BAR / 2 - rad} Q{left:.1f},{cy + BAR / 2} {left + rad:.1f},{cy + BAR / 2} H{right:.1f} Z")
            out.append(f'<path d="{d}" fill="{fill}"><title>{escape(r["name"])}: S {r["S"]:.2f}, '
                       f'net worth {r["nw"]:,.0f}</title></path>')
        style = ' font-style="italic"' if r["kind"] == "baseline" else ""
        out.append(f'<text x="{LEFT - 12}" y="{cy + 4}" font-size="13" text-anchor="end"{style}>{escape(r["name"])}</text>')
        extra = f' · {r["note"]}' if r["note"] else ""
        out.append(f'<text x="{right + 8:.1f}" y="{cy + 4}" font-size="12.5" font-weight="600">{r["S"]:.2f}'
                   f'<tspan class="s" font-weight="400">{escape(extra)}</tspan></text>')
    out.append("</g></svg>")
    return "\n".join(out)


def markdown(summary: dict) -> str:
    seeds = summary["seeds"]
    seed_txt = f"seed {seeds[0]}" if len(seeds) == 1 else f"{len(seeds)} seeds ({seeds[0]}-{seeds[-1]})"
    lines = [f"Scores on {seed_txt}. Regenerated automatically after every run.", "",
             "![Shipwreck leaderboard](results/leaderboard.svg)", "",
             "| Rank | Player | Score S | Mean net worth | Seeds | Notes |", "|---|---|---|---|---|---|"]
    rank = 0
    for r in summary["rows"]:
        if r["kind"] == "model":
            rank += 1
            name, rk = f'**{r["name"]}**', str(rank)
            notes = ", ".join(x for x in (f'effort {r["effort"]}' if r.get("effort") else "", r["note"],
                                          f'{r["harness_failures"]} harness failure(s) excluded'
                                          if r.get("harness_failures") else "") if x)
        else:
            name, rk, notes = f'*{r["name"]}*', "-", "reference"
        lines.append(f'| {rk} | {name} | {r["S"]:.2f} | {r["nw"]:,.0f} | {r["n"]} | {notes} |')
    lines.append(f'| - | *random (mean of 10)* | 0.00 | {summary["random_nw"]:,.0f} | {len(seeds)} | reference |')
    return "\n".join(lines)


def generate(runs_dir="runs/smoke", out_dir=None, readme=None) -> dict | None:
    runs_dir = pathlib.Path(runs_dir)
    out_dir = pathlib.Path(out_dir) if out_dir else ROOT / "results"
    readme = pathlib.Path(readme) if readme else ROOT / "README.md"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_p = out_dir / "baselines-cache.json"
    cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
    summary = summarize(collect(runs_dir), cache)
    cache_p.write_text(json.dumps(cache, indent=1, sort_keys=True))
    if not summary["rows"]:
        return None
    (out_dir / "leaderboard.svg").write_text(svg(summary))
    (out_dir / "leaderboard.json").write_text(json.dumps(summary, indent=1))
    if readme.exists():
        text = readme.read_text()
        if README_START in text and README_END in text:
            head, rest = text.split(README_START, 1)
            readme.write_text(head + README_START + "\n" + markdown(summary) + "\n" + README_END + rest.split(README_END, 1)[1])
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tradewinds.report")
    ap.add_argument("--runs", default="runs/smoke", help="directory of model run logs to rank")
    ap.add_argument("--out", default=None, help="output directory (default: <repo>/results)")
    a = ap.parse_args(argv)
    s = generate(a.runs, a.out)
    print("no scored runs" if not s else f"wrote leaderboard for {len(s['rows'])} players on {len(s['seeds'])} seed(s)")


if __name__ == "__main__":
    main()
