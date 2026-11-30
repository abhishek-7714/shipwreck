"""Per-zone weather: one Markov chain per zone, a noisy 2-day forecast, storm hull damage. All exogenous."""
from __future__ import annotations

from .rng import choice_weighted, randint, u


def build(seed: int, zone_names: list, c, days: int) -> dict:
    """Returns {"state": {zone: [state_idx per day]}, "forecast": {zone: [idx]}, "damage": {zone: [int]}}.

    forecast[z][d] is the forecast, issued on day d, of the state on day d + 2.
    damage[z][d] is the hull damage a ship at sea in zone z takes on day d if that day is a storm.
    """
    n_states = len(c.weather_states)
    state, forecast, damage = {}, {}, {}
    for z in zone_names:
        s = [choice_weighted(u(seed, "weather", z, 0), c.weather_start)]
        for d in range(1, days + 2):
            s.append(choice_weighted(u(seed, "weather", z, d), c.weather_trans[s[-1]]))
        state[z] = s[:days]
        fc = []
        for d in range(days):
            true = s[d + 2] if d + 2 < len(s) else s[-1]
            if u(seed, "forecast", z, d) < c.forecast_acc:
                fc.append(true)
            else:  # wrong: one of the other states, uniformly
                others = [i for i in range(n_states) if i != true]
                fc.append(others[int(u(seed, "forecast_alt", z, d) * len(others))])
        forecast[z] = fc
        damage[z] = [randint(seed, "storm_dmg", c.storm_dmg_min, c.storm_dmg_max, z, d) for d in range(days)]
    return {"state": state, "forecast": forecast, "damage": damage}
