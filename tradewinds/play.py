"""Play Shipwreck yourself: a human baseline that runs through the same harness as the models (same seed, same
observations, same rules, same log format, timed and replayable).

  uv run python -m tradewinds.play            # seed 3000, the leaderboard map
  uv run python -m tradewinds.play --seed 3001

Your FIRST game on a seed goes to runs/smoke/human/ and joins the leaderboard (models also get one blind attempt).
Later games on the same seed are saved as practice in runs/human/ and are not ranked.
"""
from __future__ import annotations

import argparse
import math
import pathlib
import textwrap

from .agents.base import Agent
from .errors import HarnessFailure
from .runner import run_episode

B, D, R, Y, G, C, RED = "\033[1m", "\033[2m", "\033[0m", "\033[33m", "\033[32m", "\033[36m", "\033[31m"
RULES = pathlib.Path(__file__).with_name("rules.md")
HELP = f"""{B}Commands{R} (case-insensitive; ports and goods can be abbreviated, e.g. "sail wex"):
  buy rum 40      buy rum max      sell rum all      buy rum 40; sell spice all   (up to 4 orders, one turn)
  sail <port>     divert <port>    continue (c)      info <port>  (60 gold + half a day: fresh prices there)
  repair 20       repair max       upgrade           wait 2
  fight | flee | pay               note <text>  (your memo, shown every turn; models get the same)
  prices   routes   rules   help   quit"""


def _match(word, options, kind):
    word = word.lower()
    hits = [o for o in options if o.lower().startswith(word)]
    exact = [o for o in options if o.lower() == word]
    if exact or len(hits) == 1:
        return (exact or hits)[0]
    raise ValueError(f"unknown {kind} '{word}'" + (f"; did you mean {', '.join(hits)}?" if hits else
                     f"; options: {', '.join(options) or 'none right now'}"))


def _max_buy(obs, good):
    ask = (obs.get("here_prices") or {}).get(good, {}).get("ask")
    if not ask:
        raise ValueError(f"{good} is not sold here")
    free = obs["ship"]["hold_max"] - obs["ship"]["hold_used"]
    q = min(free, int(obs["gold"] // ask))
    while q > 0 and q * ask * (1 + 0.00075 * q) > obs["gold"] - 1:  # buying pushes the price up (see rules)
        q -= 1
    return q


class HumanAgent(Agent):
    name = "human"

    def __init__(self):
        self.notes, self._usage = "", {"calls": 0}

    def header(self):
        return {"provider": "human", "model": "human", "effort": None}

    def usage(self):
        return dict(self._usage)

    # ---------- rendering ----------
    def render(self, o):
        ship, loc = o["ship"], o["location"]
        print("\n" + "═" * 92)
        print(f"{B}Day {o['day']:g} / 150{R}  ({o['days_left']:g} left)   Gold {B}{o['gold']:,.0f}{R}"
              + (f"  {RED}Debt {o['debt']:,.0f}{R}" if o.get("debt") else "")
              + f"   Hull {ship['hull']}/100   Hold {ship['hold_used']}/{ship['hold_max']}"
              + f"   Wage {ship['wage_per_day']:g}/day   Net worth {B}{o['net_worth']:,.0f}{R}"
              + ("   [upgraded]" if ship["upgraded"] else ""))
        if loc.get("at_port"):
            print(f"⚓ In port: {B}{loc['at_port']}{R}" + (f"  {RED}(port closed){R}" if loc.get("port_closed") else ""))
        elif loc.get("voyage"):
            v = loc["voyage"]
            print(f"⛵ At sea: {v['from']} → {B}{v['to']}{R} ({v['zone']}), ~{v['days_remaining_at_current_wind']:g} days left")
        if o["cargo"]:
            print("Cargo: " + ", ".join(f"{g} {c['qty']} (paid {c['avg_cost']:.1f})" for g, c in o["cargo"].items()))
        if o.get("here_prices"):
            print(f"{C}Prices here{R} (you sell at bid, buy at ask):  " + "   ".join(
                f"{g} {p['bid']:.1f}/{p['ask']:.1f}" for g, p in o["here_prices"].items()))
        if o.get("interrupt"):
            print(f"{Y}⚠  {o['interrupt']['reason'].replace('_', ' ')}: {o['interrupt']['detail']}{R}")
        if o.get("encounter"):
            e, fl = o["encounter"], o["encounter"].get("fight_loss", {})
            print(f"{RED}{B}🏴‍☠️  PIRATES!{R}  win a fight {e.get('p_win', 0):.0%} · escape {e.get('p_flee', 0):.0%} · "
                  f"toll {e.get('toll', 0):,.0f} gold.  A lost fight: hull {fl.get('hull')}, cargo -{fl.get('cargo_frac', 0):.0%}"
                  + (f"  {RED}{B}→ YOUR SHIP WOULD SINK{R}" if fl.get("sinks") else ""))
        if ship.get("storm_can_sink"):
            print(f"{RED}⚠  Your hull is low enough that a storm could sink you.{R}")
        if o.get("threats"):
            print("Threats: " + "; ".join(f"{t['kind'].replace('_', ' ')} in {t['zone']} (seen day {t['seen_day']:g})"
                                          for t in o["threats"]))
        for n in o.get("news") or []:
            print(f"{D}📰 {n}{R}")
        if self.notes:
            print(f"{D}📝 {self.notes}{R}")
        print(f"{G}Legal now:{R} " + self._legal_text(o["legal_actions"]))

    @staticmethod
    def _legal_text(la):
        parts = []
        for k, v in la.items():
            if k == "trade":
                if v.get("buy"):
                    parts.append("buy " + "/".join(v["buy"]))
                if v.get("sell"):
                    parts.append("sell " + "/".join(v["sell"]))
            elif isinstance(v, list):
                parts.append(f"{'info' if k == 'buy_info' else k} " + "/".join(v))
            elif k == "repair":
                parts.append(f"repair (up to {v})")
            elif v:
                parts.append(k)
        return " · ".join(parts)

    def show_prices(self, o):
        goods = list(o["ref_prices"])
        print(f"{C}Known prices elsewhere{R} (bid you'd get selling there · age in days):")
        print("  " + "port".ljust(11) + "".join(g.rjust(10) for g in goods) + "     age")
        for port, row in o["known_prices"].items():
            age = max(p["age_days"] for p in row.values())
            print("  " + port.ljust(11) + "".join(f"{row[g]['bid']:10.1f}" if g in row else "         -" for g in goods)
                  + f"   {age:5.1f}d")
        print("  " + "end value".ljust(11) + "".join(f"{0.8 * v:10.1f}" for v in o["ref_prices"].values())
              + "   (cargo left at day 150 is valued at 80% of reference)")

    def show_routes(self, o):
        w = o["weather"]
        print(f"{C}Routes from {'here' if o['location'].get('at_port') else 'your destination'}{R}:")
        for r in o["routes_from_here"]:
            z = w.get(r["zone"], {})
            print(f"  → {r['to']:<10} {r['base_days']:>4g} days  {r['zone']}  weather {z.get('now')} (in 2 days: "
                  f"{z.get('forecast_2d')})" + (f"  {RED}CLOSED{R}" if r.get("closed") else ""))

    # ---------- input ----------
    def parse(self, line, o):
        la, words = o["legal_actions"], line.split()
        cmd, args = words[0].lower(), words[1:]

        def need(key, what):  # UI guard: a command that isn't legal now is refused without costing a day
            if not la.get(key):
                raise ValueError(f"you can't {what} right now. Legal now: {self._legal_text(la)}")
        if cmd in ("c", "continue"):
            need("continue", "continue (there is no alert to answer)")
            return {"action": "continue"}
        if cmd in ("fight", "flee", "pay"):
            if cmd not in (la.get("respond") or []):
                raise ValueError(f"you can't {cmd} right now" + (" (no pirates)" if not la.get("respond") else ""))
            return {"action": "respond", "choice": cmd}
        if cmd == "upgrade":
            need("upgrade", "upgrade (already upgraded, not in port, or not enough gold)")
            return {"action": "upgrade"}
        if cmd == "wait":
            need("wait", "wait here")
            return {"action": "wait", "days": int(args[0]) if args else 1}
        if cmd in ("sail", "divert"):
            return {"action": cmd, "to": _match(args[0], la.get(cmd, []), "destination")}
        if cmd == "info":
            return {"action": "buy_info", "port": _match(args[0], la.get("buy_info", []), "port")}
        if cmd == "repair":
            need("repair", "repair (hull is full, or you're not in port)")
            cap = la.get("repair", 0) or 0
            n = cap if not args or args[0] in ("max", "all") else int(args[0])
            affordable = int(o["gold"] // 6)  # 6 gold per hull point
            return {"action": "repair", "hull": max(1, min(n, cap, affordable))}
        if cmd in ("buy", "sell") or ";" in line:
            need("trade", "trade (not in port)")
            orders, sim = [], dict(o, gold=o["gold"], ship=dict(o["ship"]))
            parts = [p.strip() for p in line.split(";") if p.strip()][:4]
            parts.sort(key=lambda p: not p.lower().startswith("sell"))  # sales first, so their gold funds the buys
            for part in parts:
                w = part.split()
                side = w[0].lower()
                if side not in ("buy", "sell") or len(w) < 2:
                    raise ValueError(f"cannot read '{part}', try 'buy rum 40'")
                pool = la.get("trade", {}).get(side, []) if side == "sell" else list((o.get("here_prices") or {}))
                good = _match(w[1], pool, "good")
                if len(w) < 3 or w[2] in ("max", "all"):
                    qty = o["cargo"].get(good, {}).get("qty", 0) if side == "sell" else _max_buy(sim, good)
                else:
                    qty = int(w[2])
                if qty <= 0:
                    raise ValueError(f"nothing to {side} for {good}")
                if side == "buy":
                    sim["gold"] -= qty * o["here_prices"][good]["ask"] * (1 + 0.00075 * qty)
                    sim["ship"]["hold_used"] += qty
                else:
                    sim["gold"] += qty * o["here_prices"][good]["bid"] * (1 - 0.00075 * qty)
                    sim["ship"]["hold_used"] -= qty
                orders.append({"side": side, "good": good, "qty": qty})
            return {"action": "trade", "orders": orders}
        raise ValueError(f"unknown command '{cmd}'. Type 'help'.")

    def act(self, obs):
        self.render(obs)
        while True:
            try:
                line = input(f"{B}> {R}").strip()
            except (EOFError, KeyboardInterrupt):
                raise HarnessFailure("player quit")
            if not line:
                continue
            low = line.lower()
            if low in ("quit", "exit"):
                raise HarnessFailure("player quit")
            if low in ("help", "h", "?"):
                print(HELP)
                continue
            if low == "prices":
                self.show_prices(obs)
                continue
            if low in ("routes", "map"):
                self.show_routes(obs)
                continue
            if low == "rules":
                print(textwrap.indent(RULES.read_text(), "  "))
                continue
            if low.startswith("note"):
                self.notes = line[4:].strip()[:1600]
                print(f"{D}memo saved{R}")
                continue
            try:
                action = self.parse(line, obs)
            except (ValueError, IndexError) as e:
                print(f"{RED}{e}{R}")
                continue
            self._usage["calls"] += 1
            return dict(action, **({"notes": self.notes} if self.notes else {}))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tradewinds.play")
    ap.add_argument("--seed", type=int, default=3000)
    a = ap.parse_args(argv)
    first = pathlib.Path("runs/smoke/human") / f"{a.seed}.jsonl"
    if first.exists():
        n = 1 + len(list(pathlib.Path("runs/human").glob(f"{a.seed}-*.jsonl")))
        out, ranked = pathlib.Path("runs/human") / f"{a.seed}-attempt{n + 1}.jsonl", False
    else:
        out, ranked = first, True
    print(f"""{B}⚓ SHIPWRECK{R} - you are the captain. Seed {a.seed}{' (the leaderboard map)' if a.seed == 3000 else ''}.
Start: 1,000 gold, a 60-unit hold, wages every day. Make as much as you can in 150 days without going bankrupt or sinking.
Prices elsewhere are OLD quotes; they move while you sail. Type {B}help{R} for commands, {B}prices{R} and {B}routes{R} to plan.
{'This first attempt is RANKED on the leaderboard.' if ranked else 'You already have a ranked game on this seed: this one is practice.'}""")
    rec = run_episode(HumanAgent(), a.seed, out)
    info = rec["info"]
    if info.get("harness_failure"):
        print(f"\n{Y}Game stopped early ({info['harness_failure']}). Saved to {out}, not ranked.{R}")
        return
    print(f"\n{B}🏁 Game over{R}: net worth {B}{rec['net_worth']:,.0f}{R}"
          + (" (bankrupt)" if info["bankrupt"] else " (sank)" if info["sunk"] else "") + f". Log: {out}")
    if ranked:
        from .report import generate
        s = generate("runs/smoke")
        if s:
            me = next(r for r in s["rows"] if r["name"] == "human")
            place = [r["name"] for r in s["rows"] if r["kind"] == "model"].index("human") + 1
            print(f"Your score S = {B}{me['S']:.2f}{R} (greedy script = 1.00). You placed {B}#{place}{R} of "
                  f"{sum(1 for r in s['rows'] if r['kind'] == 'model')} captains. README and charts updated.")


if __name__ == "__main__":
    main()
