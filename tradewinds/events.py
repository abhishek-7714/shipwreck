"""Four seeded event types: port closure, demand boom, supply glut, pirate surge. Schedule fixed at reset."""
from __future__ import annotations

from .rng import rng, u


def build(seed: int, world, c, days: int) -> list:
    """Return the full event schedule (list of dicts sorted by announce day)."""
    out = []
    eid = 0
    types = (("closure", c.closure_rate), ("boom", c.boom_rate), ("glut", c.glut_rate), ("surge", c.surge_rate))
    for d in range(1, c.horizon_days):
        for kind, rate in types:
            if u(seed, "events", kind, d) >= rate:
                continue
            r = rng(seed, "events", kind, d, "params")
            port = r.choice(world.ports)
            good = r.choice(world.goods)
            if kind == "closure":
                dur = r.randint(*c.closure_days)
                ev = {"type": "closure", "port": port, "start": d, "end": d + dur, "announce": d}
            elif kind == "boom":
                good = r.choice(world.demands[port] + [good])
                ev = {"type": "boom", "port": port, "good": good, "start": d, "end": d + r.randint(*c.boom_days),
                      "size": round(r.uniform(*c.boom_size), 3), "announce": d}
            elif kind == "glut":
                ev = {"type": "glut", "port": port, "good": good, "start": d, "end": d + 30,
                      "size": round(r.uniform(*c.glut_size), 3), "announce": d}
            else:
                zone = r.choice(world.zone_names)
                lead = r.randint(*c.surge_announce)
                ev = {"type": "surge", "zone": zone, "start": d + lead, "end": d + lead + c.surge_days, "announce": d}
            ev["id"] = eid
            eid += 1
            out.append(ev)
    return out


def price_mult(events: list, port: str, good: str, day: int, c, demands: list) -> float:
    """Multiplicative effect of events on the exogenous base price of (port, good) on a day."""
    m = 1.0
    for e in events:
        if e.get("port") != port:
            continue
        t = e["type"]
        if t == "boom" and e["good"] == good and e["start"] <= day < e["end"]:
            m *= 1 + e["size"]
        elif t == "glut" and e["good"] == good and e["start"] <= day < e["end"]:
            m *= 1 - e["size"] * 0.5 ** ((day - e["start"]) / c.glut_half_life)
        elif t == "closure" and good in demands and e["end"] <= day < e["end"] + c.closure_reopen_days:
            frac = 1 - (day - e["end"]) / c.closure_reopen_days
            m *= 1 + c.closure_reopen_boost * frac
    return m


def closed(events: list, port: str, day: float) -> bool:
    return any(e["type"] == "closure" and e["port"] == port and e["start"] <= day < e["end"] for e in events)


def surge(events: list, zone: str, day: float) -> bool:
    return any(e["type"] == "surge" and e["zone"] == zone and e["start"] <= day < e["end"] for e in events)


def describe(e: dict) -> str:
    """Public news text for an event (shown from its announce day). No hidden fields beyond what is public."""
    t = e["type"]
    if t == "closure":
        return f"d{e['announce']} Port {e['port']} closed until ~d{e['end']}"
    if t == "boom":
        return f"d{e['announce']} demand boom for {e['good']} at {e['port']}"
    if t == "glut":
        return f"d{e['announce']} supply glut of {e['good']} at {e['port']}"
    return f"d{e['announce']} pirate surge expected in {e['zone']} from ~d{e['start']} to ~d{e['end']}"
