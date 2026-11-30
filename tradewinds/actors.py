"""Rival merchants (itineraries precomputed from world-only prices) and pirate patrols. All exogenous."""
from __future__ import annotations

import math

from .rng import choice_weighted, u, uniform


def build_rivals(seed: int, world, c, days: int, pre_price, is_closed) -> list:
    """Greedy rivals on the pre-rival (world-only) price table. Returns their sales:
    [{"rival", "port", "good", "qty", "day"}]. pre_price(port, good, day) -> mid price."""
    sales = []
    half = c.spread / 2
    for ri in range(c.n_rivals):
        port = world.ports[int(u(seed, "rivals", ri, "start") * len(world.ports))]
        day = int(u(seed, "rivals", ri, "delay") * 4)
        while day < c.horizon_days:
            best, best_profit = None, 0.0
            for n in world.neighbors(port):
                arr = day + math.ceil(world.edge(port, n)["days"])
                if arr >= days or is_closed(n, arr):
                    continue
                for g in world.goods:
                    profit = pre_price(n, g, arr) * (1 - half) - pre_price(port, g, day) * (1 + half)
                    if profit > best_profit:
                        best, best_profit = (n, g, arr), profit
            if best is None:  # nothing profitable: drift to a keyed neighbor
                nbs = world.neighbors(port)
                n = nbs[int(u(seed, "rivals", ri, "drift", day) * len(nbs))]
                day += math.ceil(world.edge(port, n)["days"])
                port = n
                continue
            n, g, arr = best
            sales.append({"rival": ri, "port": n, "good": g, "qty": c.rival_qty, "day": arr})
            port, day = n, arr
    return sales


def rival_mult(sales: list, port: str, good: str, day: int, c) -> float:
    m = 1.0
    for s in sales:
        if s["port"] == port and s["good"] == good and s["day"] <= day:
            drop = c.rival_glut_per_10 * s["qty"] / 10 * 0.5 ** ((day - s["day"]) / c.rival_glut_half_life)
            m *= max(0.2, 1 - drop)
    return m


def build_patrols(seed: int, world, c, days: int) -> dict:
    """{"zone": [[zone per day] per patrol], "strength": [float per patrol]}."""
    zones_all, strength = [], []
    zn = world.zone_names
    for pi in range(c.n_patrols):
        z = zn[int(u(seed, "patrols", pi, "start") * len(zn))]
        seq = [z]
        for d in range(1, days):
            if u(seed, "patrols", pi, "move", d) >= c.patrol_stay:
                others = [x for x in zn if x != z]
                z = others[choice_weighted(u(seed, "patrols", pi, "to", d), [1] * len(others))]
            seq.append(z)
        zones_all.append(seq)
        strength.append(round(uniform(seed, "patrols", *c.patrol_strength, pi, "strength"), 2))
    return {"zone": zones_all, "strength": strength}


def attack_draw(seed: int, patrol: int, tick: int) -> float:
    """Exogenous uniform used to decide whether patrol `patrol` attacks a ship in its zone at half-day `tick`."""
    return u(seed, "patrols", "attack", patrol, tick)
