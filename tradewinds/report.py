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

from .pricing import PRICES_AS_OF, SOURCES, game_cost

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
        u = final.get("usage") or {}
        runs.append({"model": head.get("model") or head["agent"].split(":", 1)[-1], "agent": head["agent"],
                     "effort": head.get("effort"), "seed": head["seed"], "nw": final["net_worth"],
                     "info": final["info"], "minutes": game_minutes(p, final),
                     "output_tokens": u.get("output_tokens"), "parse_failures": u.get("parse_failures", 0),
                     "cost": game_cost(head.get("model") or head["agent"].split(":", 1)[-1], u),
                     "input_tokens": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                     + (u.get("cache_creation_input_tokens") or 0) if u else None})
    return runs


def game_minutes(path, final) -> float | None:
    """Wall-clock minutes for one game: logged by the runner since this was added; for older logs, estimated from
    the recorded launch time (results/timing-starts.json) to the log's write time."""
    if final.get("wall_secs") is not None:
        return final["wall_secs"] / 60
    starts_p = ROOT / "results" / "timing-starts.json"
    starts = json.loads(starts_p.read_text()) if starts_p.exists() else {}
    rel = str(pathlib.Path(path).resolve().relative_to(ROOT)) if str(path).startswith(str(ROOT)) else str(path)
    st = starts.get(rel) or starts.get(str(path))
    return (pathlib.Path(path).stat().st_mtime - st["start"]) / 60 if st else None


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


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
                     "minutes": _mean([r["minutes"] for r in mine]), "output_tokens": _mean([r["output_tokens"] for r in mine]),
                     "input_tokens": _mean([r["input_tokens"] for r in mine]),
                     "decisions": _mean([r["info"].get("decisions") for r in mine]),
                     "invalid": _mean([r["info"].get("invalid_actions") for r in mine]),
                     "parse_failures": _mean([r["parse_failures"] for r in mine]),
                     "cost": _mean([r["cost"] for r in mine]),
                     "outcome": "bankrupt" if bankrupt else "sank" if sunk else "survived",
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


XAXES = {"minutes": ("Score vs time per game", "Minutes per game", "wall-clock minutes for one 150-day game (API speed included)", lambda v: f"{v:.1f} min"),
         "cost": ("Score vs cost per game", "USD per game (list price)", f"estimated at list prices as of {PRICES_AS_OF}", lambda v: f"${v:.2f}")}


def scatter(summary: dict, key: str = "minutes") -> str:
    """Score (y) against one cost axis (x): one labelled point per model. One axis each, never a dual axis."""
    title, xlabel, sub, fmtv = XAXES[key]
    pts = [r for r in summary["rows"] if r["kind"] == "model" and r.get(key) is not None]
    W, H, L, R, T, B = 760, 420, 70, 150, 92, 52
    xmax = max(5.0 if key == "minutes" else 0.5, max(r[key] for r in pts) * 1.12)
    ylo, yhi = min(0.0, min(r["S"] for r in pts)) - 0.05, max(1.3, max(r["S"] for r in pts) * 1.08)
    x = lambda v: L + v / xmax * (W - L - R)  # noqa: E731
    y = lambda v: H - B - (v - ylo) / (yhi - ylo) * (H - T - B)  # noqa: E731
    seeds = summary["seeds"]
    seed_txt = f"seed {seeds[0]}" if len(seeds) == 1 else f"{len(seeds)} seeds"
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W + 32}" height="{H + 24}" viewBox="0 0 {W + 32} {H + 24}" '
         'role="img" aria-labelledby="t2 d2" font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
         f'<title id="t2">Shipwreck {title.lower()}</title><desc id="d2">{title} on {seed_txt}. '
         + "; ".join(f'{escape(r["name"])}: S {r["S"]:.2f}, {fmtv(r[key])}' for r in pts) + '</desc>',
         '<style>:root{--bg:#fff;--fg:#191919;--fg2:#666;--grid:#e8e8e8;--model:#257de0}'
         '@media (prefers-color-scheme: dark){:root{--bg:#0d1117;--fg:#efefef;--fg2:#9c9c9c;--grid:#262c33;--model:#338ced}}'
         'text{fill:var(--fg)} .s{fill:var(--fg2)} .g{stroke:var(--grid)} .r{stroke:var(--fg2)}</style>',
         f'<rect width="{W + 32}" height="{H + 24}" rx="8" fill="var(--bg)"/><g transform="translate(16,12)">',
         f'<text x="0" y="22" font-size="17" font-weight="600">{title}</text>',
         f'<text class="s" x="0" y="42" font-size="12.5">{seed_txt} · up and to the left is better · {sub}</text>']
    raw = xmax / 6
    step = min((c for c in (0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20) if c >= raw), default=raw)
    v = 0.0
    while v <= xmax:
        lab = f"{v:g}" if key == "minutes" else f"${v:g}"
        o.append(f'<line class="g" x1="{x(v):.1f}" x2="{x(v):.1f}" y1="{T}" y2="{H - B}"/>'
                 f'<text class="s" x="{x(v):.1f}" y="{H - B + 18}" font-size="11" text-anchor="middle">{lab}</text>')
        v = round(v + step, 4)
    v = 0.0
    while v <= yhi:
        o.append(f'<line class="g" x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}"/>'
                 f'<text class="s" x="{L - 8}" y="{y(v) + 4:.1f}" font-size="11" text-anchor="end">{v:g}</text>')
        v = round(v + 0.25, 2)
    for ref, lab in ((1.0, "greedy = 1"), (0.0, "random = 0")):
        o.append(f'<line class="r" x1="{L}" x2="{W - R}" y1="{y(ref):.1f}" y2="{y(ref):.1f}" stroke-dasharray="4 3" '
                 f'stroke-width="1.5"/><text class="s" x="{W - R + 6}" y="{y(ref) + 4:.1f}" font-size="11">{lab}</text>')
    o.append(f'<text class="s" x="{(L + W - R) / 2:.0f}" y="{H - 8}" font-size="12" text-anchor="middle">Minutes per game</text>'
             f'<text class="s" x="14" y="{(T + H - B) / 2:.0f}" font-size="12" text-anchor="middle" '
             f'transform="rotate(-90 14 {(T + H - B) / 2:.0f})">Score S</text>')
    placed = []
    for r in sorted(pts, key=lambda r: -r["S"]):
        px, py = x(r[key]), y(r["S"])
        ly = py - 9 if min(abs(py - y(0.0)), abs(py - y(1.0))) < 7 else py + 4  # keep labels off the dashed lines
        while any(abs(ly - q) < 14 and abs(px - qx) < 150 for qx, q in placed):
            ly += 14
        placed.append((px, ly))
        o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="var(--model)" stroke="var(--bg)" stroke-width="2">'
                 f'<title>{escape(r["name"])}: S {r["S"]:.2f}, {fmtv(r[key])}, '
                 f'{(r.get("output_tokens") or 0):,.0f} output tokens</title></circle>'
                 f'<text x="{px + 9:.1f}" y="{ly:.1f}" font-size="12">{escape(r["name"])}'
                 f'<tspan class="s"> {r["S"]:.2f}</tspan></text>')
    o.append("</g></svg>")
    return "\n".join(o)


def markdown(summary: dict, log_lines: list[str] | None = None) -> str:
    seeds = summary["seeds"]
    seed_txt = f"seed {seeds[0]}" if len(seeds) == 1 else f"{len(seeds)} seeds ({seeds[0]}-{seeds[-1]})"
    medals, icons = {1: "🥇", 2: "🥈", 3: "🥉"}, {"survived": "⚓", "bankrupt": "💀", "sank": "🌊"}
    fmt = lambda v, f: "-" if v is None else format(v, f)  # noqa: E731
    lines = ['<p align="center"><img src="results/podium.svg" alt="Podium" width="760"></p>', ""]
    if log_lines:
        lines += ["### 📜 Captain's Log", ""] + [f"- {x}" for x in log_lines] + [""]
    lines += ["### 🏆 Full leaderboard", "",
              "| | Captain | Score | Net worth | ⏱️ Time | 💵 Cost | Score per $ | 🧠 Output tokens | Outcome |",
              "|:-:|---|:-:|--:|--:|--:|:-:|--:|---|"]
    rank = 0
    for r in summary["rows"]:
        if r["kind"] == "model":
            rank += 1
            per = r["S"] / r["cost"] if r.get("cost") else None
            outcome = f'{icons[r["outcome"]]} {r["note"] or r["outcome"]}'
            lines.append(f'| {medals.get(rank, rank)} | **{r["name"]}** | **{r["S"]:.2f}** | {r["nw"]:,.0f} | '
                         f'{fmt(r.get("minutes"), ".1f")} min | {"-" if r.get("cost") is None else "$" + format(r["cost"], ".2f")} | '
                         f'{fmt(per, ".1f")} | {fmt(r.get("output_tokens"), ",.0f")} | {outcome} |')
        else:
            lines.append(f'| 🤖 | *{r["name"]}* | {r["S"]:.2f} | {r["nw"]:,.0f} | instant | $0 | - | - | reference |')
    lines.append(f'| 🎲 | *random (mean of 10)* | 0.00 | {summary["random_nw"]:,.0f} | instant | $0 | - | - | reference |')
    lines += ["", f"<sub>{seed_txt.capitalize()}, `medium` effort for every model. Score 0 = random agent, 1 = a simple greedy script. "
              f"Cost is estimated at list prices as of {PRICES_AS_OF}. Every metric is defined in "
              "[results/metrics.md](results/metrics.md).</sub>", "",
              "### 📈 The Race", "", '<p align="center"><img src="results/race.svg" alt="Net worth over time" width="760"></p>', "",
              "### ⚖️ Is it worth the wait, and the money?", "",
              '<table><tr><td><img src="results/score-vs-time.svg" alt="Score vs time"></td>'
              '<td><img src="results/score-vs-cost.svg" alt="Score vs cost"></td></tr></table>', ""]
    return "\n".join(lines)


METRIC_DEFS = [
    ("Score S", "(net worth - random) / (greedy - random), pooled over seeds. 0 = random agent, 1 = scripted greedy trader."),
    ("Net worth", "Gold + cargo at 0.8 x reference price + half the upgrade cost if bought, at day 150 (gold only if sunk)."),
    ("Outcome", "survived (played all 150 days), bankrupt (gold 0 with no cargo, game ends) or sank (hull 0, game ends)."),
    ("Time / game", "Wall-clock minutes for one game, including API latency. Varies with provider load."),
    ("Sec / decision", "Time per game divided by decisions."),
    ("Output tokens", "Tokens the model generated over the game, including reasoning. Reproducible measure of thinking effort."),
    ("Tokens / decision", "Output tokens divided by decisions."),
    ("Cost / game", f"Estimated USD from logged token usage at list prices as of {PRICES_AS_OF} (tradewinds/pricing.py)."),
    ("Score per $", "Score S divided by cost per game. Higher = more decision quality per dollar."),
    ("Invalid", "Actions the engine rejected (each costs one in-game day)."),
    ("Parse failures", "Replies without a usable act tool call; recovered by the retry rule unless repeated."),
    ("Empty voyages", "Share of voyages that left port with an empty hold."),
    ("Hold fill", "Average share of hold capacity used on loaded voyages."),
    ("Idle at end", "Days between the last trade and the end of a completed game."),
    ("Losing sales", "Sales below the cargo's average purchase cost."),
    ("Pirates", "Encounters and the choices made (pay / flee / fight)."),
    ("Upgrade day", "Day the hold upgrade was bought (- = never)."),
    ("Learning gain", "Second pass: variant score minus control score on the same new map."),
]


def metrics_md(summary: dict, runs_dir: pathlib.Path) -> str:
    """Full metric-based evaluation: every metric, per model, plus behaviour and learning metrics."""
    from .debrief import analyse
    seeds = summary["seeds"]
    models = [r for r in summary["rows"] if r["kind"] == "model"]
    f = lambda v, spec, suf="": "-" if v is None else format(v, spec) + suf  # noqa: E731
    L = ["# Shipwreck: full metrics", "",
         f"Generated automatically after every run. First-pass seed(s): {', '.join(map(str, seeds))}. "
         "One seed is a smoke test, not a ranking (see the README's resolution note).", "",
         "## Outcome, speed, effort and cost", "",
         "| Model | Score S | Net worth | Outcome | Time / game | Sec / decision | Decisions | Output tokens | "
         "Tokens / decision | Cost / game | Score per $ | Invalid | Parse failures |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in models:
        d = r.get("decisions") or 0
        L.append(f'| {r["name"]} | {r["S"]:.2f} | {r["nw"]:,.0f} | {r["note"] or r["outcome"]} | {f(r.get("minutes"), ".1f", " min")} | '
                 f'{f(r["minutes"] * 60 / d if r.get("minutes") and d else None, ".1f", " s")} | {f(r.get("decisions"), ".0f")} | '
                 f'{f(r.get("output_tokens"), ",.0f")} | {f(r["output_tokens"] / d if r.get("output_tokens") and d else None, ",.0f")} | '
                 f'{"-" if r.get("cost") is None else "$" + format(r["cost"], ".2f")} | '
                 f'{f(r["S"] / r["cost"] if r.get("cost") else None, ".1f")} | {f(r.get("invalid"), ".0f")} | '
                 f'{f(r.get("parse_failures"), ".0f")} |')
    L += ["", "## How each model played (behaviour, from the game logs)", "",
          "| Model | Empty voyages | Hold fill | Idle at end | Losing sales | Pirates | Upgrade day | Repairs (hull) |",
          "|---|---|---|---|---|---|---|---|"]
    for r in models:
        logs = sorted(runs_dir.glob(f'{r["agent"].replace(":", "_")}/*.jsonl'))
        if not logs:
            continue
        a = analyse(logs[0])
        fill = sum(a["loaded_fill"]) / len(a["loaded_fill"]) if a["loaded_fill"] else None
        idle = None if (a["bankrupt"] or a["sunk"]) else a["final_day"] - a["last_trade_day"]
        choices = {}
        for e in a["encounters"]:
            choices[e["choice"]] = choices.get(e["choice"], 0) + 1
        L.append(f'| {r["name"]} | {a["empty_voyages"]}/{a["voyages"]} | {f(fill * 100 if fill is not None else None, ".0f", "%")} | '
                 f'{f(idle, "g", " days")} | {sum(1 for x in a["sells"] if x["profit"] < 0)}/{len(a["sells"])} | '
                 f'{", ".join(f"{k} x{v}" for k, v in choices.items()) or "none"} | '
                 f'{f(a["upgrade_day"], "g")} | {a["repair_hull"]} |')
    try:
        from .learning import VARIANTS, collect as learning_collect
        ld = learning_collect()
    except Exception:
        ld = {"models": {}}
    if ld["models"]:
        L += ["", f"## Second pass: learning from mistakes (seed {', '.join(map(str, ld['seeds']))})", "",
              "| Model | Control | Self-reflection | Gain | Feedback | Gain | Cost of 3 games |", "|---|---|---|---|---|---|---|"]
        for m, r in sorted(ld["models"].items(), key=lambda kv: -kv[1].get("control", {"S": -9})["S"]):
            sc = lambda k: f'{r[k]["S"]:.2f}' if k in r else "-"  # noqa: E731
            gn = lambda k: f'{r[k]["S"] - r["control"]["S"]:+.2f}' if k in r and "control" in r else "-"  # noqa: E731
            costs = [r[k].get("cost") for k in VARIANTS if k in r]
            ct = "$" + format(sum(costs), ".2f") if costs and None not in costs else "-"
            L.append(f"| {m} | {sc('control')} | {sc('reflection')} | {gn('reflection')} | {sc('feedback')} | {gn('feedback')} | {ct} |")
    L += ["", "## Metric definitions", "", "| Metric | Definition |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in METRIC_DEFS]
    L += ["", "Price sources: " + ", ".join(f"[{k}]({u})" for k, u in SOURCES.items()) + "."]
    return "\n".join(L) + "\n"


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
    (out_dir / "score-vs-time.svg").write_text(scatter(summary, "minutes"))
    (out_dir / "score-vs-cost.svg").write_text(scatter(summary, "cost"))
    (out_dir / "metrics.md").write_text(metrics_md(summary, runs_dir))
    from . import visuals
    (out_dir / "podium.svg").write_text(visuals.podium(summary["rows"]))
    (out_dir / "race.svg").write_text(visuals.race(runs_dir))
    try:
        from .learning import collect as learning_collect
        ld = learning_collect()
    except Exception:
        ld = None
    log_lines = visuals.captains_log(summary["rows"], runs_dir, ld)
    (out_dir / "leaderboard.json").write_text(json.dumps(summary, indent=1))
    if readme.exists():
        text = readme.read_text()
        if README_START in text and README_END in text:
            head, rest = text.split(README_START, 1)
            readme.write_text(head + README_START + "\n" + markdown(summary, log_lines) + "\n" + README_END + rest.split(README_END, 1)[1])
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
