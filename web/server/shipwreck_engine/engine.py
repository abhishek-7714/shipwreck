"""Trade Winds v1 environment: Env per build/PLAN.md interface contract.

Time is integer half-day ticks. The world is frozen while the agent decides (Mode A). step() applies one
action and advances the world to the next decision point: idle in port, a mid-voyage interrupt, or an encounter.
"""
from __future__ import annotations

import copy

from . import encounter as enc_mod
from . import observe
from .actors import attack_draw
from .config import DEFAULT, Config
from .economy import PlayerMarket, Timeline
from .events import describe
from .rng import u

ENGINE_VERSION = "tw-1.0"
VERBS = ("trade", "sail", "divert", "continue", "buy_info", "repair", "upgrade", "wait", "respond")


class Env:
    def __init__(self, seed: int, config: Config | None = None):
        self.seed = seed
        self.c = config or DEFAULT
        self.reset()

    # ------------------------------------------------------------------ setup
    def reset(self) -> dict:
        c = self.c
        if getattr(self, "t", None) is None:     # exogenous timeline is immutable: build once per Env
            self.t = Timeline(self.seed, config=c)
        self.world = self.t.world
        self.market = PlayerMarket(self.t)
        self.tick = 0
        self.horizon_ticks = c.horizon_days * 2
        self.gold = float(c.start_gold)
        self.debt = 0.0
        self.hull = 100
        self.upgraded = False
        self.cargo = {}                      # good -> {"qty", "avg_cost"}
        start = self.world.ports[int(u(self.seed, "start_port") * len(self.world.ports))]
        self.port = start                    # None while at sea
        self.voyage = None                   # {"from","to","zone","remaining","sailed"} in base days
        self.busy_until = 0
        self.known = {p: self._quote_record(p) for p in self.world.ports}   # day-0 gazette of all ports
        self.notes = ""
        self.personal_news = []
        self.interrupt = None
        self.encounter = None
        self.seen_event_ids = {e["id"] for e in self.t.events if e["announce"] <= 0}
        self.sightings = {}                  # patrol -> (zone, day)
        self.sunk = self.bankrupt = False
        self.invalid_actions = 0
        self.decisions = 0
        self._msgs = []
        self.last_result = {"ok": True, "msg": f"start in {start} with {c.start_gold:.0f} gold"}
        self._sight()
        return self._obs()

    def _say(self, msg: str):
        self._msgs.append(msg)

    # ------------------------------------------------------------------ public API
    @property
    def config(self) -> Config:
        return self.c

    @property
    def day(self) -> float:
        return self.tick / 2

    def done(self) -> bool:
        return self.sunk or self.bankrupt or self.tick >= self.horizon_ticks

    def hold_max(self) -> int:
        return self.c.upgraded_hold if self.upgraded else self.c.hold

    def wage(self) -> float:
        return self.c.upgraded_wage if self.upgraded else self.c.wage

    def hold_used(self) -> int:
        return sum(v["qty"] for v in self.cargo.values())

    def cargo_value(self) -> float:
        return sum(v["qty"] * self.c.liquidation * self.world.ref_price[g] for g, v in self.cargo.items())

    def net_worth(self) -> float:
        c = self.c
        if self.sunk:
            return max(0.0, self.gold - self.debt)
        nw = self.gold + self.cargo_value() + (c.upgrade_resale * c.upgrade_cost if self.upgraded else 0.0) - self.debt
        return round(max(0.0, nw), 2)

    def info(self) -> dict:
        return {"day": self.day, "sunk": self.sunk, "bankrupt": self.bankrupt,
                "invalid_actions": self.invalid_actions, "decisions": self.decisions}

    def exogenous_log(self) -> list:
        return self.t.log()

    def observation(self) -> dict:
        return self._obs()

    def true_observation(self) -> dict:
        obs = self._obs()
        obs["known_prices"] = {p: {g: {**q, "age_days": 0} for g, q in self.market.quotes(p, self.day).items()}
                               for p in self.world.ports}
        return obs

    def legal_actions(self) -> dict:
        return observe.legal_actions(self)

    # ------------------------------------------------------------------ step
    def step(self, action) -> dict:
        if self.done():
            self.last_result = {"ok": False, "msg": "episode is over"}
            return self._obs()
        self.decisions += 1
        self._msgs = []
        if isinstance(action, dict) and isinstance(action.get("notes"), str):
            self.notes = action["notes"][: self.c.notes_max_chars]
        err = self._apply(action)
        if not err:
            self.last_result = {"ok": True, "msg": "; ".join(self._msgs)}
        if err:
            self.invalid_actions += 1
            self.last_result = {"ok": False, "msg": err}
            self._pass_idle(2)               # 1 day passes, same decision is faced again
            if not self.done():
                self._run()
        return self._obs()

    def _apply(self, a) -> str | None:
        """Validate and execute. Returns an error string if the action is invalid (nothing executed)."""
        if not isinstance(a, dict) or a.get("action") not in VERBS:
            return f"unknown or missing 'action'; expected one of {list(VERBS)}"
        legal = self.legal_actions()
        verb = a["action"]
        if verb not in legal:
            return f"'{verb}' is not legal now; legal: {sorted(legal)}"
        fn = getattr(self, "_do_" + verb)
        return fn(a, legal)

    # --- port actions
    def _do_trade(self, a, legal):
        orders = a.get("orders")
        if not isinstance(orders, list) or not 1 <= len(orders) <= self.c.max_orders:
            return f"'orders' must be a list of 1-{self.c.max_orders} orders"
        saved = copy.deepcopy(self.market.impact)
        err = self._trade_batch(orders)
        if err:
            self.market.impact = saved          # nothing executed
            return err

    def _trade_batch(self, orders):
        gold, cargo = self.gold, copy.deepcopy(self.cargo)
        msgs = []
        for o in orders:
            if not isinstance(o, dict):
                return "each order must be an object {side, good, qty}"
            side, good, qty = o.get("side"), o.get("good"), o.get("qty")
            if side not in ("buy", "sell") or good not in self.world.goods:
                return f"bad order {o}: side must be buy/sell, good one of {list(self.world.goods)}"
            if not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
                return f"bad order {o}: qty must be a positive integer"
            if side == "sell":
                held = cargo.get(good, {"qty": 0})["qty"]
                if qty > held:
                    return f"cannot sell {qty} {good}: holding {held}"
                price = self.market.execute(self.port, good, qty, "sell", self.day)
                gold += price * qty
                cargo[good]["qty"] -= qty
                if cargo[good]["qty"] == 0:
                    del cargo[good]
                msgs.append(f"sold {qty} {good} @ {price:.2f}")
            else:
                space = self.hold_max() - sum(v["qty"] for v in cargo.values())
                if qty > space:
                    return f"cannot buy {qty} {good}: only {space} hold space"
                price = self.market.execute(self.port, good, qty, "buy", self.day)
                if price * qty > gold + 1e-9:
                    return f"cannot afford {qty} {good} @ {price:.2f} (gold {gold:.0f})"
                gold -= price * qty
                cur = cargo.get(good, {"qty": 0, "avg_cost": 0.0})
                n = cur["qty"] + qty
                cargo[good] = {"qty": n, "avg_cost": round((cur["qty"] * cur["avg_cost"] + qty * price) / n, 2)}
                msgs.append(f"bought {qty} {good} @ {price:.2f}")
        self.gold, self.cargo = gold, cargo
        self._settle_debt()
        self.known[self.port] = self._quote_record(self.port)
        self._say("; ".join(msgs))
        self._busy(self.c.trade_days)

    def _do_sail(self, a, legal):
        to = a.get("to")
        if to not in legal["sail"]:
            return f"cannot sail to {to!r}; options: {legal['sail']}"
        e = self.world.edge(self.port, to)
        self.voyage = {"from": self.port, "to": to, "zone": e["zone"], "remaining": e["days"], "sailed": 0.0,
                       "fc_storm": self.t.forecast(e["zone"], self.day) == "storm",
                       "patrols": set(self.t.patrols_in(e["zone"], self.day))}
        self.voyage["can_sink"] = self.hull <= self.c.storm_sink_hull
        self.port = None
        self._say(f"departed {self.voyage['from']} for {to} ({e['days']} base days, {e['zone']})")
        self._run()

    def _do_buy_info(self, a, legal):
        p = a.get("port")
        if p not in legal["buy_info"]:
            return f"cannot buy info for {p!r}"
        if self.gold < self.c.buy_info_cost:
            return f"buy_info costs {self.c.buy_info_cost:.0f} gold"
        self.gold -= self.c.buy_info_cost
        self.known[p] = self._quote_record(p)
        self._say(f"bought current prices for {p}")
        self._busy(self.c.info_days)

    def _do_repair(self, a, legal):
        n = a.get("hull")
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= legal["repair"]:
            return f"'hull' must be an integer 1-{legal['repair']}"
        cost = n * self.c.repair_cost_per_hull
        if cost > self.gold:
            return f"repair of {n} costs {cost:.0f}, gold {self.gold:.0f}"
        self.gold -= cost
        self.hull += n
        self._say(f"repaired {n} hull for {cost:.0f}")
        self._busy(self.c.trade_days)

    def _do_upgrade(self, a, legal):
        if self.gold < self.c.upgrade_cost:
            return f"upgrade costs {self.c.upgrade_cost:.0f}"
        self.gold -= self.c.upgrade_cost
        self.upgraded = True
        self._say(f"hold upgraded to {self.c.upgraded_hold}")
        self._busy(self.c.trade_days)

    def _do_wait(self, a, legal):
        n = a.get("days")
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= self.c.max_wait_days:
            return f"'days' must be an integer 1-{self.c.max_wait_days}"
        self._say(f"waited {n} days")
        self._busy(n)

    # --- sea actions
    def _do_continue(self, a, legal):
        self.interrupt = None
        self.voyage["can_sink"] = self.hull <= self.c.storm_sink_hull
        self._say(f"continuing to {self.voyage['to']}")
        self._run()

    def _do_divert(self, a, legal):
        to = a.get("to")
        opts = observe.divert_options(self)
        if to not in opts:
            return f"cannot divert to {to!r}; options: {sorted(opts)}"
        v = self.voyage
        v["to"], v["remaining"], v["zone"] = to, opts[to]["base_days"], opts[to]["zone"]
        v["fc_storm"] = self.t.forecast(v["zone"], self.day) == "storm"
        v["patrols"] = set(self.t.patrols_in(v["zone"], self.day))
        v["can_sink"] = self.hull <= self.c.storm_sink_hull
        self.interrupt = None
        self._say(f"diverted to {to} ({opts[to]['base_days']} base days)")
        self._run()

    def _do_respond(self, a, legal):
        choice = a.get("choice")
        if choice not in legal["respond"]:
            return f"choice must be one of {legal['respond']}"
        e = self.encounter
        x = u(self.seed, "encounter", self.tick, e["patrol_id"], choice)
        out = enc_mod.resolve(e, choice, x)
        if out["cargo_frac"] > 0:
            for g in list(self.cargo):
                lost = int(self.cargo[g]["qty"] * out["cargo_frac"])  # floor: never exceeds the capped fraction
                self.cargo[g]["qty"] -= lost
                if self.cargo[g]["qty"] <= 0:
                    del self.cargo[g]
        if out["hull"] < 0:
            self.hull = max(0, self.hull + out["hull"])   # can reach 0 only if the offer flagged fight_loss.sinks
            if self.hull == 0:
                self.sunk = True
                self._say(f"encounter: chose {choice}, {out['outcome']}: the ship sank")
                return
        self.gold += out["gold"]
        self._settle_debt()
        self.encounter = None
        self._say(f"encounter: chose {choice}, {out['outcome']}")
        self.personal_news.append((self.day, f"d{self.day:g} pirates: {choice} -> {out['outcome']}"))
        self._run()

    # ------------------------------------------------------------------ time
    def _busy(self, days: float):
        self.busy_until = self.tick + int(round(days * 2))
        self._run()

    def _pass_idle(self, ticks: int):
        for _ in range(ticks):
            if self.done():
                return
            self.tick += 1
            self._pay_wages()
            self.busy_until = max(self.busy_until, self.tick)

    def _pay_wages(self):
        due = self.wage() / 2
        if self.gold >= due:
            self.gold -= due
        else:
            self.debt += due - self.gold
            self.gold = 0.0
            if self.debt > 15 * self.wage():
                self.bankrupt = True
                self.personal_news.append((self.day, f"d{self.day:g} crew walked off: unpaid wages"))

    def _settle_debt(self):
        pay = min(self.gold, self.debt)
        self.gold -= pay
        self.debt -= pay

    def _run(self):
        """Advance until the next decision point (or the end)."""
        while not self.done():
            if self.encounter or self.interrupt:
                return
            if self.voyage is None and self.tick >= self.busy_until:
                return
            self._tick()

    def _tick(self):
        self.tick += 1
        self._pay_wages()
        if self.done() or self.voyage is None:
            return
        v, d = self.voyage, self.day
        z = v["zone"]
        step = 0.5 * self.t.speed(z, d)
        v["remaining"] -= step
        v["sailed"] += step
        if self.tick % 2 == 0 and self.t.weather_state(z, d) == "storm":
            dmg = self.t.storm_damage(z, d)
            # ruling: storms sink only if hull was <= storm_sink_hull when the agent chose to sail/continue/divert
            self.hull = self.hull - dmg if v.get("can_sink") else max(1, self.hull - dmg)
            self.personal_news.append((d, f"d{d:g} storm in {z}: hull -{dmg}"))
            if self.hull <= 0:
                self.hull = 0
                self.sunk = True
                self._say("the ship sank in a storm")
                return
        if v["remaining"] <= 1e-9:
            self._arrive()
            return
        # encounter (exogenous draw per patrol per tick)
        hazard = self.c.encounter_hazard / 2 * (self.c.surge_mult if self.t.surge(z, d) else 1.0)
        for p in self.t.patrols_in(z, d):
            if attack_draw(self.seed, p, self.tick) < hazard:
                self.encounter = enc_mod.make(self.c, p, self.t.patrols["strength"][p], self.hull,
                                              self.t.speed(z, d), self.cargo_value(), self.net_worth(), self.gold)
                self._sight()
                return
        # interrupts (checked once per day)
        if self.tick % 2:
            return
        self._sight()
        reasons = []
        storm = self.t.forecast(z, d) == "storm"
        if storm and not v["fc_storm"]:
            reasons.append(f"forecast for {z}: storm expected around d{int(d) + 2}")
        v["fc_storm"] = storm
        now = set(self.t.patrols_in(z, d))
        if now and not v["patrols"]:
            reasons.append(f"pirate patrol sighted in {z}")
        v["patrols"] = now
        for e in self.t.events:
            if e["id"] in self.seen_event_ids or e["announce"] > d:
                continue
            self.seen_event_ids.add(e["id"])
            if e.get("port") == v["to"] or e.get("zone") == z:
                reasons.append("news: " + describe(e))
        if reasons:
            self.interrupt = {"reason": _reason_code(reasons[0]), "detail": "; ".join(reasons)}

    def _arrive(self):
        v = self.voyage
        self.port, self.voyage = v["to"], None
        self.busy_until = self.tick
        closed = self.t.closed(self.port, self.day)
        if not closed:
            self.known[self.port] = self._quote_record(self.port)
        self._say(f"arrived at {self.port}" + (" (port CLOSED: anchored outside)" if closed else ""))
        self._sight()

    def _sight(self):
        """Record patrols visible from the current zone (public threat info)."""
        z = self.voyage["zone"] if self.voyage else self.world.zones[self.world.ports.index(self.port)]
        for p in self.t.patrols_in(z, self.day):
            self.sightings[p] = (z, self.day)

    # ------------------------------------------------------------------ helpers
    def _quote_record(self, port: str) -> dict:
        return {"day": self.day, "quotes": self.market.quotes(port, self.day)}

    def _obs(self) -> dict:
        return observe.build(self)


def _reason_code(text: str) -> str:
    if text.startswith("forecast"):
        return "forecast_changed"
    if text.startswith("pirate"):
        return "pirate_patrol_sighted"
    return "event"


def _demo_policy(obs: dict) -> dict:
    """Tiny scripted policy for the CLI smoke session (not a baseline)."""
    L = obs["legal_actions"]
    if "respond" in L:
        return {"action": "respond", "choice": "pay" if "pay" in L["respond"] else "flee"}
    if "continue" in L:
        return {"action": "continue"}
    here = obs["here_prices"] or {}
    sell = [{"side": "sell", "good": g, "qty": v["qty"]} for g, v in obs["cargo"].items()
            if g in here and here[g]["bid"] > v["avg_cost"]]
    if sell and "trade" in L:
        return {"action": "trade", "orders": sell[:4]}
    if not obs["cargo"] and "trade" in L and L["trade"]["buy"]:
        g = min(L["trade"]["buy"], key=lambda x: here[x]["ask"] / obs["ref_prices"][x])
        qty = int(min(obs["ship"]["hold_max"], (obs["gold"] - 200) // here[g]["ask"]))
        if qty > 0:
            return {"action": "trade", "orders": [{"side": "buy", "good": g, "qty": qty}], "notes": f"bought {g}"}
    if "sail" in L:
        return {"action": "sail", "to": L["sail"][int(obs["day"]) % len(L["sail"])]}
    return {"action": "wait", "days": 1}


def main(argv=None):
    import argparse
    import json
    ap = argparse.ArgumentParser(description="Trade Winds engine smoke session")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--steps", type=int, default=20)
    ap.add_argument("--actions", help="JSONL file of actions to play instead of the demo policy")
    ap.add_argument("--show-obs", action="store_true", help="print the full final observation")
    args = ap.parse_args(argv)
    scripted = [json.loads(x) for x in open(args.actions)] if args.actions else None
    env = Env(args.seed)
    obs = env.reset()
    for i in range(args.steps if not scripted else len(scripted)):
        if env.done():
            break
        a = scripted[i] if scripted else _demo_policy(obs)
        obs = env.step(a)
        r = obs["last_action_result"]
        print(f"{i:3d} d{obs['day']:<6} gold={obs['gold']:<9} hull={obs['ship']['hull']:<3} "
              f"at={obs['location']['at_port'] or 'sea'} {json.dumps(a)} -> {'ok' if r['ok'] else 'INVALID'}: {r['msg'][:70]}"
              + (f" | interrupt: {obs['interrupt']['reason']}" if obs["interrupt"] else "")
              + (" | ENCOUNTER" if obs["encounter"] else ""))
    if args.show_obs:
        print(json.dumps(obs, indent=1))
    print("final:", json.dumps({"net_worth": env.net_worth(), "info": env.info(), "obs_chars": len(json.dumps(obs))}))


if __name__ == "__main__":
    main()
