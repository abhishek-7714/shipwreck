"""Bounded JSON observation and legal actions. Shows only public information (no hidden fields)."""
from __future__ import annotations


def divert_options(env) -> dict:
    """While at sea: {port: {"base_days", "zone"}}. Turn back to `from` (days already sailed), go via `from` to one
    of its neighbors, or go on through `to` to one of its neighbors. Excludes the current destination and closed ports."""
    v, w = env.voyage, env.world
    opts = {}

    def add(p, days, zone):
        if p == v["to"] or env.t.closed(p, env.day):
            return
        if p not in opts or days < opts[p]["base_days"]:
            opts[p] = {"base_days": round(days, 2), "zone": zone}

    back_zone = w.edge(v["from"], v["to"])["zone"] if w.edge(v["from"], v["to"]) else v["zone"]
    add(v["from"], max(v["sailed"], 0.5), back_zone)
    for n in w.neighbors(v["from"]):
        add(n, v["sailed"] + w.edge(v["from"], n)["days"], w.edge(v["from"], n)["zone"])
    for n in w.neighbors(v["to"]):
        add(n, max(v["remaining"], 0) + w.edge(v["to"], n)["days"], w.edge(v["to"], n)["zone"])
    return opts


def legal_actions(env) -> dict:
    if env.done():
        return {}
    if env.encounter:
        return {"respond": ["fight", "flee"] + (["pay"] if env.encounter["can_pay"] else [])}
    if env.voyage is not None:
        if env.interrupt:
            return {"continue": True, "divert": sorted(divert_options(env))}
        return {}
    c, w, port = env.c, env.world, env.port
    legal = {"wait": True}
    sail = [n for n in w.neighbors(port) if not env.t.closed(n, env.day)]
    if sail:
        legal["sail"] = sail
    if env.t.closed(port, env.day):          # anchored outside a closed port
        return legal
    space = env.hold_max() - env.hold_used()
    quotes = env.market.quotes(port, env.day)
    buy = [g for g in w.goods if space > 0 and quotes[g]["ask"] <= env.gold]
    sell = sorted(env.cargo)
    if buy or sell:
        legal["trade"] = {"buy": buy, "sell": sell}
    if env.gold >= c.buy_info_cost:
        legal["buy_info"] = [p for p in w.ports if p != port]
    max_rep = min(100 - env.hull, int(env.gold // c.repair_cost_per_hull))
    if max_rep > 0:
        legal["repair"] = max_rep
    if not env.upgraded and env.gold >= c.upgrade_cost:
        legal["upgrade"] = True
    return legal


def build(env) -> dict:
    c, w, t, day = env.c, env.world, env.t, env.day
    at_port = env.port
    closed_here = bool(at_port) and t.closed(at_port, day)
    loc = {"at_port": at_port, "port_closed": closed_here, "voyage": None}
    if env.voyage:
        v = env.voyage
        spd = t.speed(v["zone"], day)
        loc["voyage"] = {"from": v["from"], "to": v["to"], "zone": v["zone"],
                         "base_days_remaining": round(max(v["remaining"], 0), 2),
                         "days_remaining_at_current_wind": round(max(v["remaining"], 0) / spd, 1)}
    here_zone = env.voyage["zone"] if env.voyage else w.zones[w.ports.index(at_port)]
    known = {}
    for p, rec in env.known.items():
        if p == at_port and not closed_here:
            continue
        age = round(day - rec["day"], 1)
        known[p] = {g: {"bid": q["bid"], "ask": q["ask"], "age_days": age} for g, q in rec["quotes"].items()}
    routes_port = at_port or (env.voyage["to"] if env.voyage else None)
    routes = [{"to": n, "zone": w.edge(routes_port, n)["zone"], "base_days": w.edge(routes_port, n)["days"],
               "closed": t.closed(n, day)} for n in w.neighbors(routes_port)]
    threats = sorted(({"zone": z, "kind": "pirate_patrol", "seen_day": sd} for z, sd in env.sightings.values()),
                     key=lambda x: -x["seen_day"])[: c.max_threats]
    news = sorted(t.news_until(day) + env.personal_news)[-c.max_news:]
    obs = {
        "day": day,
        "days_left": round(c.horizon_days - day, 1),
        "done": env.done(),
        "gold": round(env.gold, 2),
        "debt": round(env.debt, 2),
        "net_worth": env.net_worth(),
        "ship": {"hull": env.hull, "hold_used": env.hold_used(), "hold_max": env.hold_max(),
                 "upgraded": env.upgraded, "wage_per_day": env.wage(),
                 "storm_can_sink": env.hull <= c.storm_sink_hull},
        "cargo": {g: dict(v) for g, v in sorted(env.cargo.items())},
        "location": loc,
        "here_zone": here_zone,
        "here_prices": env.market.quotes(at_port, day) if at_port and not closed_here else None,
        "known_prices": known,
        "routes_from_here": routes,           # at sea: routes from the destination port
        "weather": {z: {"now": t.weather_state(z, day), "forecast_2d": t.forecast(z, day)} for z in w.zone_names},
        "threats": threats,
        "news": [n for _, n in news],
        "interrupt": env.interrupt,
        "encounter": {k: v for k, v in env.encounter.items() if k != "can_pay"} if env.encounter else None,
        "last_action_result": env.last_result,
        "legal_actions": legal_actions(env),
        "ref_prices": dict(w.ref_price),
        "notes": env.notes,
    }
    if env.interrupt and env.voyage:
        obs["divert_options"] = divert_options(env)
    return obs
