"""Second-pass (learning) benchmark: can a model use what went wrong in its first game?

Pass 1 = a model's existing game on --pass1-seed (runs/smoke). Pass 2 = a NEW seed, the same for every model, played
three ways so the lessons are the only difference:
  control     no lessons
  reflection  the model reads a factual summary of its pass-1 game and writes its own lessons (self-reflection)
  feedback    a fixed rule-based critic (tradewinds.debrief) tells it its pass-1 mistakes
Learning gain = S(variant) - S(control) on the pass-2 seed.

  python -m tradewinds.learning --agent anthropic:claude-haiku-5-5 --effort medium --variant reflection
  python -m tradewinds.learning --report          # rebuild results/learning.svg + README table only
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import statistics
from xml.sax.saxutils import escape

from . import debrief
from .pricing import game_cost
from .report import ROOT, _baselines, game_minutes
from .runner import agent_dir, make_agent, run_episode

VARIANTS = ("control", "reflection", "feedback")
COLORS = {"control": ("#8a8a8a", "#8a8a8a"), "reflection": ("#257de0", "#338ced"), "feedback": ("#f47230", "#e76624")}
LABELS = {"control": "Control (no lessons)", "reflection": "Self-reflection", "feedback": "Feedback"}
START, END = "<!-- learning:start -->", "<!-- learning:end -->"


def _cache():
    p = ROOT / "results" / "baselines-cache.json"
    return p, (json.loads(p.read_text()) if p.exists() else {})


def lessons_for(agent, variant: str, pass1_log: pathlib.Path) -> str | None:
    if variant == "control":
        return None
    cp, cache = _cache()
    facts = debrief.analyse(pass1_log)
    greedy = _baselines(facts["seed"], cache)["greedy"]
    cp.write_text(json.dumps(cache, indent=1, sort_keys=True))
    if variant == "feedback":
        return debrief.feedback_text(debrief.critique(facts, greedy))
    return agent.complete(agent.rules, debrief.REFLECT_PROMPT + debrief.summary(facts, greedy))[:2500]


def run(spec, effort, variant, seed, pass1_dir, pass1_seed, out, dry_run=False, fresh=False):
    pass1_log = pathlib.Path(pass1_dir) / agent_dir(spec, 0) / f"{pass1_seed}.jsonl"
    if not pass1_log.exists():
        raise SystemExit(f"no pass-1 log for {spec}: {pass1_log}")
    agent = make_agent(spec, seed, effort=effort, dry_run=dry_run)
    tag = f"[{spec.split(':', 1)[1]} | {variant}]"
    dest = pathlib.Path(out) / variant / agent_dir(spec, 0)
    dest.mkdir(parents=True, exist_ok=True)
    saved = dest / f"{seed}.lessons.txt"
    if saved.exists() and not fresh:  # resuming: the model gets exactly the lessons it had before (no new call)
        text = saved.read_text().strip()
        print(f"{tag} reusing saved lessons ({len(text)} chars)", flush=True)
    else:
        text = lessons_for(agent, variant, pass1_log)
    if text:
        agent.add_lessons(text, variant, str(pass1_log))
        (dest / f"{seed}.lessons.txt").write_text(text + "\n")
        print(f"{tag} lessons given to the model:\n{text}\n", flush=True)
    else:
        print(f"{tag} no lessons (control)\n", flush=True)
    rec = run_episode(agent, seed, dest / f"{seed}.jsonl", live=tag, resume=not fresh)
    print(f"{tag} FINAL net worth {rec['net_worth']:,.0f}  {rec['info']}", flush=True)
    if not dry_run:
        generate(out)
    return rec


def collect(out="runs/pass2", pass1_dir="runs/smoke", pass1_seed=3000):
    cp, cache = _cache()
    rows, seeds = {}, set()
    for p in sorted(pathlib.Path(out).glob("*/*/*.jsonl")):
        variant = p.parent.parent.name
        lines = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
        head, fin = lines[0], lines[-1]
        if variant not in VARIANTS or fin.get("type") != "final" or fin["info"].get("harness_failure"):
            continue
        model = head.get("model") or head["agent"].split(":", 1)[-1]
        b = _baselines(head["seed"], cache)
        seeds.add(head["seed"])
        rows.setdefault(model, {"agent": head["agent"]})[variant] = {
            "S": (fin["net_worth"] - b["random"]) / (b["greedy"] - b["random"]), "nw": fin["net_worth"],
            "bankrupt": fin["info"]["bankrupt"], "sunk": fin["info"]["sunk"], "day": fin["info"]["day"],
            "minutes": game_minutes(p, fin), "output_tokens": (fin.get("usage") or {}).get("output_tokens"),
            "cost": game_cost(model, fin.get("usage"))}
    for model, r in rows.items():  # pass-1 score on its own seed, for context
        p1 = pathlib.Path(pass1_dir) / r["agent"].replace(":", "_") / f"{pass1_seed}.jsonl"
        if p1.exists():
            fin, b = json.loads(p1.read_text().splitlines()[-1]), _baselines(pass1_seed, cache)
            r["pass1_S"] = (fin["net_worth"] - b["random"]) / (b["greedy"] - b["random"])
    cp.write_text(json.dumps(cache, indent=1, sort_keys=True))
    return {"seeds": sorted(seeds), "pass1_seed": pass1_seed, "models": rows}


def svg(data) -> str:
    models = sorted(data["models"], key=lambda m: -data["models"][m].get("control", {"S": -9})["S"])
    vals = [v["S"] for m in models for k, v in data["models"][m].items() if k in VARIANTS]
    W, LEFT, RIGHT, TOP, BAR, GAP = 760, 190, 170, 104, 12, 2
    group = 3 * (BAR + GAP) + 16
    H = TOP + group * len(models) + 40
    lo, hi = min(0.0, min(vals)), max(1.25, max(vals) * 1.1)
    x = lambda v: LEFT + (v - lo) / (hi - lo) * (W - LEFT - RIGHT)  # noqa: E731
    seed = f"seed {data['seeds'][0]}" if len(data["seeds"]) == 1 else f"{len(data['seeds'])} seeds"
    css = ":root{--bg:#fff;--fg:#191919;--fg2:#666;--grid:#e8e8e8;" + "".join(
        f"--{k}:{c[0]};" for k, c in COLORS.items()) + "}@media (prefers-color-scheme: dark){:root{--bg:#0d1117;" \
        "--fg:#efefef;--fg2:#9c9c9c;--grid:#262c33;" + "".join(f"--{k}:{c[1]};" for k, c in COLORS.items()) + \
        "}}text{fill:var(--fg)} .s{fill:var(--fg2)} .g{stroke:var(--grid)} .r{stroke:var(--fg2)}"
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W + 32}" height="{H + 24}" viewBox="0 0 {W + 32} {H + 24}" '
         f'role="img" aria-labelledby="t d" font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
         f'<title id="t">Shipwreck second-pass benchmark</title><desc id="d">Score S on {seed} per model for control, '
         f'self-reflection and feedback.</desc><style>{css}</style>',
         f'<rect width="{W + 32}" height="{H + 24}" rx="8" fill="var(--bg)"/><g transform="translate(16,12)">',
         '<text x="0" y="22" font-size="17" font-weight="600">Shipwreck second pass: learning from mistakes</text>',
         f'<text class="s" x="0" y="42" font-size="12.5">Score S on {seed} (new map) · random = 0, greedy = 1 · '
         f'updated {datetime.date.today().isoformat()}</text>']
    lx = 0
    for k in VARIANTS:
        o.append(f'<rect x="{lx}" y="56" width="12" height="12" rx="3" fill="var(--{k})"/>'
                 f'<text x="{lx + 18}" y="66" font-size="12">{LABELS[k]}</text>')
        lx += 30 + 7 * len(LABELS[k])
    for ref, lab in ((0.0, "random"), (1.0, "greedy")):
        o.append(f'<line class="r" x1="{x(ref):.1f}" x2="{x(ref):.1f}" y1="{TOP - 8}" y2="{H - 34}" stroke-width="1.5" '
                 f'stroke-dasharray="4 3"/><text class="s" x="{x(ref):.1f}" y="{TOP - 14}" font-size="11" '
                 f'text-anchor="middle">{lab}</text>')
    for i, m in enumerate(models):
        r, y0 = data["models"][m], TOP + i * group
        o.append(f'<text x="{LEFT - 12}" y="{y0 + group / 2 - 4}" font-size="13" text-anchor="end">{escape(m)}</text>')
        for j, k in enumerate(VARIANTS):
            if k not in r:
                continue
            v, cy = r[k], y0 + j * (BAR + GAP)
            a, b = sorted((x(0.0), x(v["S"])))
            if b - a > 0.5:
                o.append(f'<rect x="{a:.1f}" y="{cy}" width="{b - a:.1f}" height="{BAR}" rx="3" fill="var(--{k})">'
                         f'<title>{escape(m)} {LABELS[k]}: S {v["S"]:.2f}</title></rect>')
            note = " · bankrupt" if v["bankrupt"] else " · sank" if v["sunk"] else ""
            delta = f" ({v['S'] - r['control']['S']:+.2f})" if k != "control" and "control" in r else ""
            o.append(f'<text x="{b + 6:.1f}" y="{cy + BAR - 2}" font-size="11.5" font-weight="600">{v["S"]:.2f}'
                     f'<tspan class="s" font-weight="400">{escape(delta + note)}</tspan></text>')
    o.append("</g></svg>")
    return "\n".join(o)


def markdown(data) -> str:
    seed = data["seeds"][0] if len(data["seeds"]) == 1 else f"{data['seeds'][0]}-{data['seeds'][-1]}"
    lines = [f"Pass 1 = each model's game on seed {data['pass1_seed']}. Pass 2 = seed {seed}, a new map, played three ways. "
             "Gain = variant minus control. Regenerated automatically after every second-pass run.", "",
             "![Shipwreck second pass](results/learning.svg)", "",
             "| Model | Pass 1 S | Control | Self-reflection | Gain | Feedback | Gain | Time per game (C / R / F) |",
             "|---|---|---|---|---|---|---|---|"]
    f = lambda r, k: f'{r[k]["S"]:.2f}' + (" (bankrupt)" if r[k]["bankrupt"] else "") if k in r else "-"  # noqa: E731
    g = lambda r, k: f'{r[k]["S"] - r["control"]["S"]:+.2f}' if k in r and "control" in r else "-"  # noqa: E731
    for m, r in sorted(data["models"].items(), key=lambda kv: -kv[1].get("control", {"S": -9})["S"]):
        p1 = f'{r["pass1_S"]:.2f}' if "pass1_S" in r else "-"
        t = " / ".join(f'{r[k]["minutes"]:.0f}' if k in r and r[k].get("minutes") is not None else "-" for k in VARIANTS)
        lines.append(f"| **{m}** | {p1} | {f(r, 'control')} | {f(r, 'reflection')} | {g(r, 'reflection')} | "
                     f"{f(r, 'feedback')} | {g(r, 'feedback')} | {t} min |")
    return "\n".join(lines)


def generate(out="runs/pass2"):
    data = collect(out)
    if not data["models"]:
        return None
    res = ROOT / "results"
    (res / "learning.svg").write_text(svg(data))
    (res / "learning.json").write_text(json.dumps(data, indent=1))
    readme = ROOT / "README.md"
    t = readme.read_text()
    if START in t and END in t:
        head, rest = t.split(START, 1)
        readme.write_text(head + START + "\n" + markdown(data) + "\n" + END + rest.split(END, 1)[1])
    return data


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tradewinds.learning")
    ap.add_argument("--agent")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--variant", choices=VARIANTS)
    ap.add_argument("--seed", type=int, default=3001, help="pass-2 seed (the same for every model)")
    ap.add_argument("--pass1-dir", default="runs/smoke")
    ap.add_argument("--pass1-seed", type=int, default=3000)
    ap.add_argument("--out", default="runs/pass2")
    ap.add_argument("--dry-run", action="store_true", help="fake client, no API calls")
    ap.add_argument("--fresh", action="store_true", help="start over (new lessons, new game) instead of resuming")
    ap.add_argument("--report", action="store_true", help="only rebuild the chart and README table")
    a = ap.parse_args(argv)
    if a.report:
        print("no second-pass runs yet" if not generate(a.out) else "learning report updated")
        return
    if not (a.agent and a.variant):
        ap.error("--agent and --variant are required")
    run(a.agent, a.effort, a.variant, a.seed, a.pass1_dir, a.pass1_seed, a.out, a.dry_run, a.fresh)


if __name__ == "__main__":
    main()
