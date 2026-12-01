"""Fun, auto-generated visuals for the README: a podium, "The Race" (net worth over 150 days), and the
Captain's Log (highlights written from the metrics). All SVGs carry light and dark palettes."""
from __future__ import annotations

import json
import pathlib
from xml.sax.saxutils import escape

from .debrief import analyse
from .engine import Env

FONT = 'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif"'
SERIES = [("#257de0", "#338ced"), ("#f47230", "#e76624"), ("#00b894", "#00a888"), ("#f2a600", "#d28e05"),
          ("#ee7fac", "#e24d8b"), ("#008a17", "#0aac23"), ("#6a4ce2", "#9887ef"), ("#ec4647", "#eb6263")]
BASE_CSS = (":root{--bg:#fff;--fg:#191919;--fg2:#666;--grid:#e8e8e8;--gold:#d4a017;--silver:#9aa4ae;--bronze:#b5733b;"
            "--block:#eef3fa}@media (prefers-color-scheme: dark){:root{--bg:#0d1117;--fg:#efefef;--fg2:#9c9c9c;"
            "--grid:#262c33;--gold:#e8b931;--silver:#b8c1cb;--bronze:#cf8a50;--block:#161d27}}"
            "text{fill:var(--fg)} .s{fill:var(--fg2)} .g{stroke:var(--grid)}")


def _frame(w, h, body, title, desc, extra_css=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-labelledby="t d" {FONT}><title id="t">{escape(title)}</title><desc id="d">{escape(desc)}</desc>'
            f'<style>{BASE_CSS}{extra_css}</style><rect width="{w}" height="{h}" rx="10" fill="var(--bg)"/>'
            + body + "</svg>")


def podium(rows: list[dict]) -> str:
    top = [r for r in rows if r["kind"] == "model"][:3]
    W, H = 760, 300
    x0 = (W - (3 * 150 + 2 * 12)) // 2  # centre the three blocks
    slots = [(1, x0, 150, "--silver", "2"), (0, x0 + 162, 190, "--gold", "1"), (2, x0 + 324, 115, "--bronze", "3")]
    body = ['<text x="24" y="36" font-size="18" font-weight="700">🏆 Podium</text>',
            '<text class="s" x="24" y="58" font-size="12.5">Top three AI captains by score S (greedy script = 1.00)</text>']
    for i, x, h, color, n in slots:
        if i >= len(top):
            continue
        r, y = top[i], H - 20 - h
        body.append(f'<rect x="{x}" y="{y}" width="150" height="{h}" rx="8" fill="var(--block)" stroke="var({color})" stroke-width="2"/>'
                    f'<circle cx="{x + 75}" cy="{y + 34}" r="20" fill="var({color})"/>'
                    f'<text x="{x + 75}" y="{y + 41}" font-size="20" font-weight="800" text-anchor="middle" style="fill:#fff">{n}</text>'
                    f'<text x="{x + 75}" y="{y + 82}" font-size="26" font-weight="800" text-anchor="middle">{r["S"]:.2f}</text>'
                    f'<text class="s" x="{x + 75}" y="{y + 102}" font-size="11.5" text-anchor="middle">score S</text>'
                    f'<text x="{x + 75}" y="{y - 12}" font-size="14" font-weight="700" text-anchor="middle">{escape(r["name"])}</text>')
    body.append(f'<line class="g" x1="40" x2="{W - 40}" y1="{H - 20}" y2="{H - 20}" stroke-width="2"/>')
    return _frame(W, H, "".join(body), "Shipwreck podium",
                  "; ".join(f'{n}. {r["name"]} {r["S"]:.2f}' for n, r in enumerate(top, 1)))


def _trajectory(log: pathlib.Path) -> list[tuple[float, float]]:
    lines = [json.loads(x) for x in log.read_text().splitlines() if x.strip()]
    env = Env(lines[0]["seed"])
    env.reset()
    pts = [(0.0, env.net_worth())]
    for s in (x for x in lines if x.get("type") == "step"):
        obs = env.step(s["action"])
        pts.append((obs["day"], env.net_worth()))
    # one point per day (end-of-day value) keeps the line readable
    by_day = {}
    for d, v in pts:
        by_day[int(d)] = v
    return sorted(by_day.items())


def race(runs_dir: pathlib.Path) -> str:
    logs = sorted(runs_dir.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime)  # first run = first colour, stable
    series = []
    for i, log in enumerate(logs):
        head = json.loads(log.read_text().splitlines()[0])
        series.append((head.get("model") or head["agent"], _trajectory(log), SERIES[i % len(SERIES)], f"c{i}"))
    W, H, L, R, T, B = 760, 400, 56, 200, 70, 44
    ymax = max(v for _, tr, _, _ in series for _, v in tr) * 1.05
    x = lambda d: L + d / 150 * (W - L - R)  # noqa: E731
    y = lambda v: H - B - max(v, 0) / ymax * (H - T - B)  # noqa: E731
    css = "".join(f".{k}{{stroke:{c[0]};fill:{c[0]}}}" for _, _, c, k in series)
    css += "@media (prefers-color-scheme: dark){" + "".join(f".{k}{{stroke:{c[1]};fill:{c[1]}}}" for _, _, c, k in series) + "}"
    body = ['<text x="24" y="34" font-size="18" font-weight="700">📈 The Race</text>',
            '<text class="s" x="24" y="54" font-size="12.5">Net worth over the 150-day voyage, all captains on the same map. '
            'Dips are cargo purchases; ✕ = game over.</text>']
    for d in range(0, 151, 25):
        body.append(f'<line class="g" x1="{x(d):.1f}" x2="{x(d):.1f}" y1="{T}" y2="{H - B}"/><text class="s" x="{x(d):.1f}" '
                    f'y="{H - B + 18}" font-size="11" text-anchor="middle">day {d}</text>')
    step = 10000 if ymax > 30000 else 5000
    for v in range(0, int(ymax) + 1, step):
        body.append(f'<line class="g" x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}"/><text class="s" x="{L - 8}" '
                    f'y="{y(v) + 4:.1f}" font-size="11" text-anchor="end">{v // 1000}k</text>')
    ends = []
    for name, tr, _, k in series:
        path = " ".join(f"{'M' if j == 0 else 'L'}{x(d):.1f},{y(v):.1f}" for j, (d, v) in enumerate(tr))
        body.append(f'<path class="{k}" d="{path}" fill="none" stroke-width="2" stroke-linejoin="round" style="fill:none"/>')
        d, v = tr[-1]
        if d < 149:  # ended early: bankrupt or sunk
            body.append(f'<g class="{k}" stroke-width="2.5"><line x1="{x(d) - 5:.1f}" y1="{y(v) - 5:.1f}" x2="{x(d) + 5:.1f}" '
                        f'y2="{y(v) + 5:.1f}"/><line x1="{x(d) - 5:.1f}" y1="{y(v) + 5:.1f}" x2="{x(d) + 5:.1f}" y2="{y(v) - 5:.1f}"/></g>')
        ends.append([y(v), name, k, v, d])
    ends.sort()
    for i in range(1, len(ends)):  # keep end labels 14px apart
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 14)
    for ly, name, k, v, d in ends:
        lab = f"{name}  {v / 1000:.1f}k" if d >= 149 else f"{name}  ✕ day {d:g}"
        body.append(f'<circle class="{k}" cx="{W - R + 10}" cy="{ly - 4:.1f}" r="4"/><text x="{W - R + 18}" y="{ly:.1f}" '
                    f'font-size="11.5">{escape(lab)}</text>')
    return _frame(W, H, "".join(body), "Shipwreck: the race", "Net worth over 150 days per model. " + "; ".join(
        f"{n}: {tr[-1][1]:,.0f} at day {tr[-1][0]:g}" for n, tr, _, _ in series), css)


def captains_log(rows: list[dict], runs_dir: pathlib.Path, learning: dict | None = None) -> list[str]:
    """Short highlights computed from the metrics. Every line is a fact from the logs."""
    models = [r for r in rows if r["kind"] == "model"]
    if not models:
        return []
    facts = {}
    for r in models:
        logs = sorted(runs_dir.glob(f'{r["agent"].replace(":", "_")}/*.jsonl'))
        if logs:
            facts[r["name"]] = analyse(logs[0])
    out = [f'🏆 **Top captain:** {models[0]["name"]} finished with a score of {models[0]["S"]:.2f} '
           f'({models[0]["nw"]:,.0f} gold).']
    priced = [r for r in models if r.get("cost")]
    if priced:
        b = max(priced, key=lambda r: r["S"] / r["cost"])
        out.append(f'💸 **Best value:** {b["name"]} scored {b["S"]:.2f} for ${b["cost"]:.2f} a game '
                   f'({b["S"] / b["cost"]:.1f} points per dollar).')
    alive = [r for r in models if r["outcome"] == "survived" and r.get("output_tokens") and r.get("decisions")]
    if alive:
        lean = min(alive, key=lambda r: r["output_tokens"] / r["decisions"])
        heavy = max(alive, key=lambda r: r["output_tokens"] / r["decisions"])
        out.append(f'🧠 **Leanest thinker:** {lean["name"]} used {lean["output_tokens"] / lean["decisions"]:,.0f} output tokens '
                   f'per decision. **Heaviest:** {heavy["name"]} used {heavy["output_tokens"] / heavy["decisions"]:,.0f}.')
    timed = [r for r in models if r.get("minutes") and r["outcome"] == "survived"]  # full games only
    if timed:
        fast, slow = min(timed, key=lambda r: r["minutes"]), max(timed, key=lambda r: r["minutes"])
        out.append(f'⏱️ **Fastest full game:** {fast["name"]} ({fast["minutes"]:.1f} min). '
                   f'**Slowest:** {slow["name"]} ({slow["minutes"]:.1f} min).')
    for n, f in facts.items():
        if f["bankrupt"]:
            why = []
            if f["upgrade_day"] is not None and (f["gold_after_upgrade"] or 0) < 10 * f["wage_after_upgrade"]:
                why.append(f'bought the ship upgrade on day {f["upgrade_day"]:g} with almost all its gold')
            if f["voyages"] and f["empty_voyages"] / f["voyages"] >= 0.5:
                why.append(f'sailed {f["empty_voyages"]} of {f["voyages"]} voyages with an empty hold')
            out.append(f'💀 **Went under:** {n} went bankrupt on day {f["final_day"]:g}' + (" after it " + " and ".join(why) if why else "") + ".")
        elif f["sunk"]:
            out.append(f'🌊 **Shipwrecked:** {n} sank on day {f["final_day"]:g}.')
    idle = [(f["final_day"] - f["last_trade_day"], n) for n, f in facts.items() if not (f["bankrupt"] or f["sunk"])]
    if idle and max(idle)[0] >= 5:
        d, n = max(idle)
        out.append(f'😴 **Dropped anchor early:** {n} stopped trading {d:g} days before the end and paid wages while idle.')
    enc = [(n, e["choice"]) for n, f in facts.items() for e in f["encounters"]]
    if enc:
        fights = sum(1 for _, c in enc if c == "fight")
        out.append(f'🏴‍☠️ **Pirates:** {len(enc)} encounters across all captains; '
                   + ("nobody chose to fight. Every captain paid the toll." if not fights else f"{fights} fights."))
    if learning and learning.get("models"):
        gains = [(r["reflection"]["S"] - r["control"]["S"], m) for m, r in learning["models"].items()
                 if "reflection" in r and "control" in r]
        if gains:
            g, m = max(gains)
            out.append(f'🎓 **Best learner:** {m} improved by {g:+.2f} on a new map after writing its own lessons.')
    return out
