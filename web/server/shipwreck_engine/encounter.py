"""Defensive pirate encounters: fight / flee / pay with shown odds, one keyed roll, 25% loss cap."""
from __future__ import annotations

import math


def floor_to(x, nd):
    """Round down, so a capped amount never rounds up past its cap."""
    return math.floor(x * 10 ** nd + 1e-9) / 10 ** nd


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def make(c, patrol_id: int, strength: float, hull: int, speed: float, cargo_value: float, net_worth: float,
         gold: float) -> dict:
    """Build the public encounter offer shown to the player."""
    p_win = clamp(c.p_win_base * (0.5 + hull / 200) / strength, 0.05, 0.95)
    p_flee = clamp(c.p_flee_base * speed / strength ** 0.5, 0.05, 0.95)
    toll = max(c.toll_min, c.toll_frac * cargo_value)
    toll = min(toll, c.loss_cap * max(net_worth, 0.0))          # 25% cap applies to the toll too
    cargo_frac = c.fight_cargo_frac
    if cargo_value > 0:                                          # 25% cap on the cargo loss of a lost fight
        cargo_frac = min(cargo_frac, c.loss_cap * max(net_worth, 0.0) / cargo_value)
    return {
        "patrol_id": patrol_id,
        "p_win": round(p_win, 2),
        "p_flee": round(p_flee, 2),
        "toll": floor_to(toll, 2),
        "can_pay": gold >= toll,
        "fight_loss": {"hull": -c.fight_hull, "cargo_frac": floor_to(cargo_frac, 3), "sinks": hull - c.fight_hull <= 0},
        "fight_win": {"bounty": c.bounty},
    }


def resolve(enc: dict, choice: str, x: float) -> dict:
    """Resolve with uniform draw x. Returns the outcome {"outcome", "hull", "cargo_frac", "gold"} as deltas."""
    lose = {"hull": enc["fight_loss"]["hull"], "cargo_frac": enc["fight_loss"]["cargo_frac"], "gold": 0.0}
    if choice == "pay":
        return {"outcome": "paid", "hull": 0, "cargo_frac": 0.0, "gold": -enc["toll"]}
    if choice == "flee":
        if x < enc["p_flee"]:
            return {"outcome": "escaped", "hull": 0, "cargo_frac": 0.0, "gold": 0.0}
        return {"outcome": "caught", **lose}
    if x < enc["p_win"]:
        return {"outcome": "won", "hull": 0, "cargo_frac": 0.0, "gold": enc["fight_win"]["bounty"]}
    return {"outcome": "lost", **lose}
