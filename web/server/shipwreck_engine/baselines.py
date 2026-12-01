"""Baselines (decision §4): random (score 0), greedy (score 1, frozen), cautious = greedy + 4 rules, donothing (G5).
They read ONLY the observation dict, plus public rule numbers from config."""
from __future__ import annotations

from .agents.base import Agent
from .config import DEFAULT
from .rng import rng


def _held(obs):
    return {g: int(v["qty"]) for g, v in (obs.get("cargo") or {}).items() if int(v.get("qty", 0)) > 0}


def _free(obs):
    s = obs.get("ship") or {}
    return int(s.get("hold_max", 0) - s.get("hold_used", 0))


def _stormy(obs, zone):
    w = (obs.get("weather") or {}).get(zone) or {}
    return "storm" in f"{w.get('now', '')} {w.get('forecast_2d', '')}"


def _repairable(la):
    r = la.get("repair")
    return r if isinstance(r, (int, float)) and not isinstance(r, bool) and r >= 1 else 0


class RandomAgent(Agent):
    """Uniform over legal verbs, then uniform over that verb's legal arguments. Own keyed RNG."""

    def __init__(self, seed: int, run_idx: int = 0):
        self.name, self.seed, self.run_idx, self.k = f"random#{run_idx}", seed, run_idx, 0

    def act(self, obs):
        r = rng(self.seed, "baseline_random", self.run_idx, self.k)
        self.k += 1
        la, here, held, free, gold = obs.get("legal_actions") or {}, obs.get("here_prices") or {}, _held(obs), \
            _free(obs), float(obs.get("gold", 0))
        trade = la.get("trade") or {}
        sells = [g for g in trade.get("sell", []) if held.get(g)]
        buys = [g for g in trade.get("buy", []) if g in here and free > 0 and gold >= here[g].get("ask", 1e9)]
        opts = ["sell"] * bool(sells) + ["buy"] * bool(buys) + \
            [v for v in ("sail", "divert", "buy_info", "respond") if la.get(v)] + ["repair"] * bool(_repairable(la)) + \
            [v for v in ("upgrade", "continue", "wait") if la.get(v)]
        v = r.choice(opts) if opts else "wait1"
        if v == "sell":
            g = r.choice(sells)
            return {"action": "trade", "orders": [{"side": "sell", "good": g, "qty": r.randint(1, held[g])}]}
        if v == "buy":
            g = r.choice(buys)
            q = r.randint(1, max(1, min(free, int(gold // here[g]["ask"]))))
            return {"action": "trade", "orders": [{"side": "buy", "good": g, "qty": q}]}
        arg = {"sail": "to", "divert": "to", "buy_info": "port", "respond": "choice"}.get(v)
        if arg:
            return {"action": v, arg: r.choice(la[v] if v == "respond" else sorted(la[v]))}
        if v == "repair":
            return {"action": "repair", "hull": r.randint(1, int(la["repair"]))}
        if v.startswith("wait"):
            return {"action": "wait", "days": 1 if v == "wait1" else r.randint(1, 3)}
        return {"action": v}


class DoNothingAgent(Agent):
    name = "donothing"

    def act(self, obs):
        la = obs.get("legal_actions") or {}
        if la.get("respond"):
            return {"action": "respond", "choice": "pay" if "pay" in la["respond"] else la["respond"][0]}
        return {"action": "continue"} if la.get("continue") else {"action": "wait", "days": 10}


class GreedyAgent(Agent):
    """Greedy (fixed spec, never tuned; score anchor 1.0).

    Encounter: fight. Interrupt at sea: continue. In port, in priority order:
    (1) hull < 30: repair as much as affordable;
    (2) one trade batch: sell every held good whose bid here >= the best last-known bid at any sailable port
        (or >= 1.25 x its average cost); then, if the hold is empty after selling, buy the good with the largest
        positive (best last-known bid at a sailable port - ask here), with 85% of gold, up to the free hold;
    (3) gold >= 2 x upgrade cost: upgrade;
    (4) sail to the sailable port with the highest last-known bid for the largest held good; with nothing held,
        sail to the sailable port with the oldest or missing quotes.
    Ignores quote age, weather, wages and risk.
    """

    name = "greedy"
    # Parameters of cautious's rule 3; greedy's values switch it off.
    repair_below, upgrade_gold, age_decay, reserve_days, min_days_buy, min_days_upgrade = \
        30, 2 * DEFAULT.upgrade_cost, 1.0, 0, 0, 0

    # Hooks for cautious's rules 1, 2 and 4; greedy's versions are neutral.
    def respond(self, obs):
        return "fight"

    def interrupt(self, obs):
        return None

    def ports(self, obs):
        return sorted(obs["legal_actions"].get("sail") or [])

    def info_for(self, obs, dest):
        return None

    # --- shared logic ---
    def _route(self, obs, port):
        return next((r for r in obs.get("routes_from_here") or [] if r["to"] == port), None)

    def _wage(self, obs):
        return float((obs.get("ship") or {}).get("wage_per_day", DEFAULT.wage))

    def reserve(self, obs):
        return self.reserve_days * self._wage(obs)

    def best_dest(self, obs, good, qty):
        best, best_v = None, None
        for p in self.ports(obs):
            q = ((obs.get("known_prices") or {}).get(p) or {}).get(good)
            if not q or "bid" not in q:
                continue
            v = float(q["bid"]) * max(0.5, self.age_decay ** float(q.get("age_days", 0))) * qty
            if best_v is None or v > best_v:
                best, best_v = p, v
        return best, best_v

    def pick_buy(self, obs, budget, free):
        here, best = obs.get("here_prices") or {}, None
        budget = 0.85 * (budget - self.reserve(obs))
        for g in sorted((obs["legal_actions"].get("trade") or {}).get("buy", [])):
            ask = float(here[g]["ask"]) if g in here else 0.0
            qty = int(min(free, budget // ask)) if ask > 0 else 0
            dest, dv = self.best_dest(obs, g, qty) if qty >= 1 else (None, None)
            if dv is not None and dv - ask * qty > 0 and (best is None or dv - ask * qty > best[0]):
                best = (dv - ask * qty, g, qty, dest)
        return best

    def act(self, obs):
        la = obs.get("legal_actions") or {}
        if la.get("respond"):
            c = self.respond(obs)
            return {"action": "respond", "choice": c if c in la["respond"] else la["respond"][0]}
        if la.get("continue") or la.get("divert"):
            return self.interrupt(obs) or ({"action": "continue"} if la.get("continue")
                                           else {"action": "divert", "to": sorted(la["divert"])[0]})
        here, held, gold = obs.get("here_prices") or {}, _held(obs), float(obs.get("gold", 0))
        days_left = float(obs.get("days_left", 0))
        n = int(min(_repairable(la), max(0.0, gold - self.reserve(obs)) // DEFAULT.repair_cost_per_hull))
        if float((obs.get("ship") or {}).get("hull", 100)) < self.repair_below and n >= 1:
            return {"action": "repair", "hull": n}
        if la.get("trade") is not None:
            orders, proceeds, free = [], 0.0, _free(obs)
            for g, q in sorted(held.items()):
                if g not in la["trade"].get("sell", []) or g not in here:
                    continue
                bid, dv = float(here[g]["bid"]), self.best_dest(obs, g, q)[1]
                avg = float(obs["cargo"][g].get("avg_cost", 0) or 0)
                if dv is None or bid * q >= dv or (avg > 0 and bid >= 1.25 * avg):
                    orders.append({"side": "sell", "good": g, "qty": q})
                    proceeds, free = proceeds + 0.9 * bid * q, free + q
            buy = days_left >= self.min_days_buy and set(held) <= {o["good"] for o in orders} \
                and self.pick_buy(obs, gold + proceeds, free)  # only when the hold is empty after these sales
            if buy:
                info = self.info_for(obs, buy[3])
                if info and not orders:
                    return info          # refresh the destination quote before committing gold
                if not info:             # (with sales pending, buy next turn after the refresh)
                    orders.append({"side": "buy", "good": buy[1], "qty": buy[2]})
            if orders:
                return {"action": "trade", "orders": orders[:4]}
        if la.get("upgrade") and gold >= self.upgrade_gold and days_left >= self.min_days_upgrade:
            return {"action": "upgrade"}
        if la.get("sail"):
            if held:
                g = max(held, key=lambda x: (held[x], x))
                dest = self.best_dest(obs, g, held[g])[0]
                if dest:
                    return self.info_for(obs, dest) or {"action": "sail", "to": dest}
            kp = obs.get("known_prices") or {}
            age = lambda p: max([q.get("age_days", 0) for q in (kp.get(p) or {}).values()] or [1e9])  # noqa: E731
            return {"action": "sail", "to": max(self.ports(obs), key=lambda p: (age(p), p))}
        return {"action": "wait", "days": 1}


class CautiousGreedyAgent(GreedyAgent):
    """Greedy + 4 rules (decision §4). FROZEN after the leader's bug-fix ruling; changes go via the leader.
    1. pay the toll when p_win < 0.6, or when the observation flags that a fight loss would sink the ship;
    2. storms: a route is risky only if its own zone has a storm now or forecast AND hull - 25 <= 30 (25 = the worst
       storm day). Skip risky routes (unless all are risky). On an interrupt with the current zone risky, divert to
       the non-risky option with the best age-discounted known bid for the largest held good;
    3. discount quotes by age (3%/day, floor 50%); keep 8 days of wages in reserve (wages are not charged per leg:
       they are paid in port too, so they are sunk), stop buying with < 8 days left, repair below hull 60,
       upgrade only with >= 40 days left;
    4. buy_info on the chosen destination when its quote is > 6 days old and the leg is >= 4 days.
    Bug-fix ruling (once): divert target was alphabetical, wages were charged per leg, and the storm filter ignored
    hull."""

    name = "cautious"
    repair_below, upgrade_gold, age_decay, reserve_days, min_days_buy, min_days_upgrade = \
        60, DEFAULT.upgrade_cost + 800, 0.97, 8, 8, 40

    def respond(self, obs):
        enc = obs.get("encounter") or {}
        return "pay" if float(enc.get("p_win", 0.0)) < 0.6 or (enc.get("fight_loss") or {}).get("sinks") else "fight"

    def _risky(self, obs, zone):
        return _stormy(obs, zone) and float((obs.get("ship") or {}).get("hull", 100)) - 25 <= 30

    def interrupt(self, obs):
        la, voy, held = obs["legal_actions"], (obs.get("location") or {}).get("voyage") or {}, _held(obs)
        if not (la.get("divert") and voy.get("zone") and self._risky(obs, voy["zone"])):
            return None
        calm = sorted(p for p in la["divert"] if self._route(obs, p) and p != voy.get("to")
                      and not self._risky(obs, self._route(obs, p)["zone"]))
        g = max(held, key=lambda x: (held[x], x)) if held else None
        value = lambda p: self.best_dest(dict(obs, legal_actions={"sail": [p]}), g, 1)[1] or 0.0  # noqa: E731
        return {"action": "divert", "to": max(calm, key=value) if g else calm[0]} if calm else None

    def ports(self, obs):
        ps = super().ports(obs)
        return [p for p in ps if not (self._route(obs, p) and self._risky(obs, self._route(obs, p)["zone"]))] or ps

    def info_for(self, obs, dest):
        if dest not in (obs["legal_actions"].get("buy_info") or []) \
                or float((self._route(obs, dest) or {}).get("base_days", 4)) < 4 \
                or float(obs.get("gold", 0)) < DEFAULT.buy_info_cost + self.reserve(obs):
            return None
        ages = [q.get("age_days", 0) for q in ((obs.get("known_prices") or {}).get(dest) or {}).values()]
        return {"action": "buy_info", "port": dest} if not ages or min(ages) > 6 else None


def make(name: str, seed: int, run_idx: int = 0) -> Agent:
    return {"random": lambda: RandomAgent(seed, run_idx), "greedy": GreedyAgent, "cautious": CautiousGreedyAgent,
            "donothing": DoNothingAgent}[name]()
