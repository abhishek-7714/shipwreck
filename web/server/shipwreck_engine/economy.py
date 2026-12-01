"""Two-layer prices.

Layer 1 (exogenous, precomputed at reset, identical for every policy on a seed):
    base[port][good][day] = port_base x seasonal drift x exp(OU noise) x events x rival gluts
Layer 2 (endogenous, deterministic, per player): player_impact[port][good], -1.5% per 10 units sold
(+ for buys), half-life 5 days.  mid = base x (1 + impact); bid/ask = mid x (1 -/+ spread/2).

`Timeline` bundles every exogenous element (weather, events, patrols, rivals, prices) and
produces the exogenous log without any agent.
"""
from __future__ import annotations

import math

from . import actors, events, weather
from .config import DEFAULT
from .rng import rng, u
from .worldgen import generate


class Timeline:
    def __init__(self, seed: int, world=None, config=None):
        c = self.c = config or DEFAULT
        self.seed = seed
        self.world = w = world or generate(seed, c)
        self.days = c.horizon_days + 3
        self.weather = weather.build(seed, w.zone_names, c, self.days)
        self.events = events.build(seed, w, c, self.days)
        self.patrols = actors.build_patrols(seed, w, c, self.days)

        # pre-rival price table: OU + seasonal + events
        pre = {}
        for p in w.ports:
            pre[p] = {}
            for g in w.goods:
                phase = 2 * math.pi * u(seed, "season", p, g)
                x, row = 0.0, []
                for d in range(self.days):
                    if d > 0:
                        x = x * (1 - c.ou_theta) + c.ou_sigma * rng(seed, "market", p, g, d).gauss(0, 1)
                    season = 1 + c.season_amp * math.sin(2 * math.pi * d / c.season_period + phase)
                    em = events.price_mult(self.events, p, g, d, c, w.demands[p])
                    row.append(w.port_base[p][g] * season * math.exp(x) * em)
                pre[p][g] = row
        self.rival_sales = actors.build_rivals(
            seed, w, c, self.days, lambda p, g, d: pre[p][g][min(d, self.days - 1)],
            lambda p, d: events.closed(self.events, p, d))
        self.base = {p: {g: [max(c.price_min, pre[p][g][d] * actors.rival_mult(self.rival_sales, p, g, d, c))
                             for d in range(self.days)] for g in w.goods} for p in w.ports}

    # --- queries (day may be float; prices use the integer day) ---
    def _d(self, day) -> int:
        return max(0, min(int(day), self.days - 1))

    def base_mid(self, port: str, good: str, day) -> float:
        return self.base[port][good][self._d(day)]

    def weather_state(self, zone: str, day) -> str:
        return self.c.weather_states[self.weather["state"][zone][self._d(day)]]

    def forecast(self, zone: str, day) -> str:
        return self.c.weather_states[self.weather["forecast"][zone][self._d(day)]]

    def speed(self, zone: str, day) -> float:
        return self.c.weather_speed[self.weather["state"][zone][self._d(day)]]

    def storm_damage(self, zone: str, day) -> int:
        return self.weather["damage"][zone][self._d(day)]

    def closed(self, port: str, day) -> bool:
        return events.closed(self.events, port, day)

    def surge(self, zone: str, day) -> bool:
        return events.surge(self.events, zone, day)

    def patrols_in(self, zone: str, day) -> list:
        d = self._d(day)
        return [i for i, seq in enumerate(self.patrols["zone"]) if seq[d] == zone]

    def news_until(self, day) -> list:
        """Public news items announced on or before `day`, oldest first: (day, text)."""
        items = [(e["announce"], events.describe(e)) for e in self.events if e["announce"] <= day]
        items += [(s["day"], f"d{s['day']} rival merchant docked at {s['port']} with {s['good']}")
                  for s in self.rival_sales if s["day"] <= day]
        return sorted(items)

    def log(self) -> list:
        """World-only timeline, one dict per day. Identical for every policy on the same seed."""
        w, out = self.world, []
        for d in range(self.c.horizon_days + 1):
            out.append({
                "day": d,
                "base_price": {p: {g: round(self.base[p][g][d], 4) for g in w.goods} for p in w.ports},
                "weather": {z: self.weather_state(z, d) for z in w.zone_names},
                "forecast_2d": {z: self.forecast(z, d) for z in w.zone_names},
                "closed": [p for p in w.ports if self.closed(p, d)],
                "events": [e for e in self.events if e["announce"] == d],
                "rival_sales": [s for s in self.rival_sales if s["day"] == d],
                "patrol_zones": [seq[d] for seq in self.patrols["zone"]],
            })
        return out


class PlayerMarket:
    """Layer 2: the player's own price impact. Deterministic, local to one player."""

    def __init__(self, timeline: Timeline):
        self.t = timeline
        self.c = timeline.c
        self.impact = {}  # (port, good) -> (value, day_set)

    def current_impact(self, port: str, good: str, day: float) -> float:
        v, d0 = self.impact.get((port, good), (0.0, day))
        return v * 0.5 ** ((day - d0) / self.c.impact_half_life)

    def mid(self, port: str, good: str, day: float, extra: float = 0.0) -> float:
        imp = max(self.c.impact_floor, self.current_impact(port, good, day) + extra)
        return max(self.c.price_min, self.t.base_mid(port, good, day) * (1 + imp))

    def quote(self, port: str, good: str, day: float) -> dict:
        m = self.mid(port, good, day)
        h = self.c.spread / 2
        return {"bid": round(m * (1 - h), 2), "ask": round(m * (1 + h), 2)}

    def quotes(self, port: str, day: float) -> dict:
        return {g: self.quote(port, g, day) for g in self.t.world.goods}

    def execute(self, port: str, good: str, qty: int, side: str, day: float) -> float:
        """Apply a trade; return the per-unit price paid (buy) or received (sell).
        Units execute at the mid-point of the impact the order causes."""
        delta = self.c.impact_per_10 * qty / 10 * (1 if side == "buy" else -1)
        h = self.c.spread / 2
        unit_mid = self.mid(port, good, day, extra=delta / 2)
        price = unit_mid * (1 + h) if side == "buy" else unit_mid * (1 - h)
        self.impact[(port, good)] = (self.current_impact(port, good, day) + delta, day)
        return round(price, 4)


if __name__ == "__main__":
    import json
    import sys
    s = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    lg = Timeline(s).log()
    print(json.dumps(lg[0], indent=1)[:1500])
    print("days:", len(lg), "events:", sum(len(x["events"]) for x in lg),
          "rival sales:", sum(len(x["rival_sales"]) for x in lg))
