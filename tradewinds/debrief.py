"""Second-pass (learning) benchmark: turn a finished game log into (a) a factual summary the model can reflect on,
and (b) rule-based feedback from a fixed critic, identical for every model. Nothing here calls a model."""
from __future__ import annotations

import json
import pathlib
import re

from .engine import Env

TRADE_RE = re.compile(r"(bought|sold) (\d+) (\w+) @ ([\d.]+)")
CHECKPOINTS = (25, 50, 75, 100, 125, 150)


def analyse(log_path) -> dict:
    """Replay a log and extract decision-level facts."""
    lines = [json.loads(x) for x in pathlib.Path(log_path).read_text().splitlines() if x.strip()]
    head, steps = lines[0], [x for x in lines if x.get("type") == "step"]
    env = Env(head["seed"])
    obs, cfg = env.reset(), env.config
    f = {"seed": head["seed"], "model": head.get("model") or head["agent"], "nw_by_day": {}, "voyages": 0,
         "empty_voyages": 0, "loaded_fill": [], "wait_days": 0.0, "sells": [], "encounters": [], "repair_hull": 0,
         "upgrade_day": None, "gold_after_upgrade": None, "last_trade_day": 0.0, "invalid": 0}
    for s in steps:
        a, before = s["action"], obs
        if a["action"] in ("sail", "divert"):
            qty = sum(v["qty"] for v in before["cargo"].values())
            f["voyages"] += 1
            if qty == 0:
                f["empty_voyages"] += 1
            else:
                f["loaded_fill"].append(qty / before["ship"]["hold_max"])
        if a["action"] == "wait":
            f["wait_days"] += a.get("days", 0)
        if a["action"] == "respond" and before.get("encounter"):
            enc = before["encounter"]
            f["encounters"].append({"choice": a.get("choice"), "p_win": enc.get("p_win"), "p_flee": enc.get("p_flee")})
        obs = env.step(a)
        res = obs["last_action_result"]
        if not res.get("ok", True):
            f["invalid"] += 1
        if a["action"] == "repair" and res.get("ok", True):
            f["repair_hull"] += a.get("hull", 0)
        if a["action"] == "upgrade" and res.get("ok", True):
            f["upgrade_day"], f["gold_after_upgrade"] = before["day"], obs["gold"]
        if a["action"] == "trade":
            for side, qty, good, price in TRADE_RE.findall(res.get("msg", "")):
                f["last_trade_day"] = before["day"]
                if side == "sold":
                    cost = before["cargo"].get(good, {}).get("avg_cost", float(price))
                    f["sells"].append({"good": good, "qty": int(qty), "buy": round(cost, 2),
                                       "sell": float(price), "profit": round(int(qty) * (float(price) - cost))})
        for d in CHECKPOINTS:
            if before["day"] < d <= obs["day"] or (d not in f["nw_by_day"] and obs["day"] >= d):
                f["nw_by_day"].setdefault(d, round(env.net_worth()))
    info = env.info()
    f.update(final_nw=round(env.net_worth()), final_day=info["day"], bankrupt=info["bankrupt"], sunk=info["sunk"],
             decisions=len(steps), hold_upgraded=cfg.upgraded_hold, hold_base=cfg.hold,
             wage_after_upgrade=cfg.upgraded_wage, upgrade_cost=cfg.upgrade_cost, horizon=cfg.horizon_days)
    return f


def summary(f: dict, greedy_nw: float | None = None) -> str:
    """Facts only, no judgement: what the model reflects on in the self-reflection variant."""
    out = "completed all %d days" % f["horizon"] if not (f["bankrupt"] or f["sunk"]) else \
          ("went bankrupt on day %g" % f["final_day"] if f["bankrupt"] else "sank on day %g" % f["final_day"])
    profits = sorted(f["sells"], key=lambda x: x["profit"])
    lines = [f"Outcome: {out}. Final net worth {f['final_nw']:,} (started with 1,000 gold). {f['decisions']} decisions, "
             f"{f['invalid']} invalid actions.",
             "Net worth by day: " + ", ".join(f"day {d}: {v:,}" for d, v in sorted(f["nw_by_day"].items())) + ".",
             (f"Ship upgrade: bought on day {f['upgrade_day']:g}, leaving {f['gold_after_upgrade']:,.0f} gold "
              f"(daily wage then {f['wage_after_upgrade']:g})." if f["upgrade_day"] is not None else "Ship upgrade: never bought."),
             f"Voyages: {f['voyages']}, of which {f['empty_voyages']} sailed with an empty hold. "
             + (f"Loaded voyages used on average {100 * sum(f['loaded_fill']) / len(f['loaded_fill']):.0f}% of the hold."
                if f["loaded_fill"] else ""),
             f"Sales: {len(f['sells'])}, realized profit {sum(x['profit'] for x in f['sells']):,} gold, "
             f"{sum(1 for x in f['sells'] if x['profit'] < 0)} sold at a loss.",
             "Best sales: " + "; ".join(f"{x['qty']} {x['good']} bought {x['buy']:g}, sold {x['sell']:g} ({x['profit']:+,})"
                                       for x in profits[::-1][:3]) + "." if profits else "No sales.",
             ("Losing sales: " + "; ".join(f"{x['qty']} {x['good']} bought {x['buy']:g}, sold {x['sell']:g} ({x['profit']:+,})"
                                           for x in profits[:2] if x["profit"] < 0) + ".")
             if any(x["profit"] < 0 for x in profits) else "",
             f"Days spent waiting: {f['wait_days']:g}. Last trade on day {f['last_trade_day']:g} of {f['final_day']:g}.",
             f"Pirate encounters: {len(f['encounters'])}"
             + (" (" + ", ".join(f"{e['choice']} at p_win {e['p_win']:.2f}" for e in f["encounters"]) + ")." if f["encounters"] else "."),
             f"Hull points repaired: {f['repair_hull']}."]
    if greedy_nw is not None:
        lines.append(f"For reference, a simple scripted greedy trader ended this same map with net worth {greedy_nw:,.0f}.")
    return "\n".join(x for x in lines if x)


def critique(f: dict, greedy_nw: float | None = None) -> list[str]:
    """Fixed rule-based critic, identical for every model. Generic wording: no ports, days or goods from this map."""
    m = []
    if f["bankrupt"]:
        m.append(f"You went bankrupt on day {f['final_day']:g} of {f['horizon']}: gold reached 0 with no cargo, which ends "
                 "the game. Daily wages are charged every day, sailing or not, so idle days and empty voyages drain cash.")
    if f["sunk"]:
        m.append("Your ship sank, which ends the game and loses all cargo. Repair before sailing into storm risk and "
                 "pay pirates when a lost fight would sink you.")
    if f["upgrade_day"] is not None and f["gold_after_upgrade"] is not None and \
            f["gold_after_upgrade"] < 10 * f["wage_after_upgrade"]:
        m.append(f"You bought the ship upgrade while it left you only {f['gold_after_upgrade']:,.0f} gold, less than 10 days "
                 "of the higher wage, so you could not afford a full cargo afterwards. Upgrade only when you can still "
                 "fill the bigger hold.")
    end_idle = f["final_day"] - f["last_trade_day"]
    if not (f["bankrupt"] or f["sunk"]) and end_idle >= 5:
        m.append(f"You stopped trading {end_idle:g} days before the end and paid wages while idle. Short round trips "
                 "were still profitable; keep trading until the last few days, as long as a sale can complete before day "
                 f"{f['horizon']}.")
    if f["voyages"] >= 4 and f["empty_voyages"] / f["voyages"] >= 0.3:
        m.append(f"{f['empty_voyages']} of your {f['voyages']} voyages sailed with an empty hold. Buy cargo for the "
                 "next destination before leaving a port, including on return legs.")
    if f["loaded_fill"] and sum(f["loaded_fill"]) / len(f["loaded_fill"]) < 0.6:
        m.append(f"Your loaded voyages used only {100 * sum(f['loaded_fill']) / len(f['loaded_fill']):.0f}% of the hold "
                 "on average. A voyage costs the same wages whatever you carry; fill the hold when the margin is positive.")
    losers = [x for x in f["sells"] if x["profit"] < 0]
    if len(losers) >= 2:
        m.append(f"{len(losers)} of your sales lost money. Remote prices are stale quotes that drift; discount old "
                 "quotes and check the margin after the price impact of large sales.")
    bad_fights = [e for e in f["encounters"] if e["choice"] == "fight" and (e["p_win"] or 1) < 0.5]
    if bad_fights:
        m.append(f"You fought pirates {len(bad_fights)} time(s) with less than a 50% chance of winning. Compare the "
                 "expected loss of a fight with the known toll.")
    if f["wait_days"] >= 10 and not any("stopped trading" in x for x in m):
        m.append(f"You spent {f['wait_days']:g} days waiting in port while wages ran.")
    if greedy_nw and f["final_nw"] < greedy_nw:
        m.append(f"Your final net worth ({f['final_nw']:,}) was below a simple scripted greedy trader on the same map "
                 f"({greedy_nw:,.0f}).")
    return m or ["The critic found no major mistakes. Keep the same overall approach."]


REFLECT_PROMPT = (
    "You just finished a game of Shipwreck. Below is a factual summary of how it went. Your next game will be on a "
    "DIFFERENT map, with different ports, prices and events.\n\nWrite the lessons you want to carry into the next game: "
    "what went wrong, what went right, and concrete rules for your next game. General strategy only; do not mention "
    "specific ports, days or prices from this map. At most 250 words, plain text.\n\nGame summary:\n")


def feedback_text(mistakes: list[str]) -> str:
    return "A reviewer analysed your previous game and found these mistakes:\n" + "\n".join(f"- {x}" for x in mistakes)
