"""All tunable numbers for Trade Winds v1 in one place (decision.md: '(tune)' values).

Gate failures are fixed by changing numbers here, never by adding mechanics.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Config:
    # --- world (worldgen) ---
    n_ports: int = 10
    n_zones: int = 3
    goods: tuple = ("spice", "cloth", "sugar", "rum", "timber")
    good_base: tuple = (48.0, 30.0, 20.0, 36.0, 24.0)  # mean price per good
    base_jitter: float = 0.30          # per-port base price +-30%
    produce_factor: float = 0.75       # produced goods are cheap
    demand_factor: float = 1.28        # demanded goods are expensive
    edge_days_min: float = 2.0
    edge_days_max: float = 6.0
    extra_edges: int = 5               # chords added to the ring
    max_degree: int = 4

    # --- clock ---
    horizon_days: int = 150

    # --- ship ---
    start_gold: float = 1000.0
    hold: int = 60
    wage: float = 25.0
    upgrade_cost: float = 1500.0
    upgraded_hold: int = 100
    upgraded_wage: float = 40.0
    repair_cost_per_hull: float = 6.0

    # --- action time costs (days) ---
    trade_days: float = 0.5
    info_days: float = 0.5
    invalid_days: float = 1.0
    buy_info_cost: float = 60.0
    max_orders: int = 4
    max_wait_days: int = 10
    notes_max_chars: int = 1600        # ~400 tokens

    # --- economy ---
    spread: float = 0.10               # bid/ask spread around mid
    impact_per_10: float = 0.015       # player price impact per 10 units
    impact_half_life: float = 5.0      # days
    impact_floor: float = -0.6         # player impact never pushes price below 40% of base
    ou_sigma: float = 0.08             # daily log-price noise
    ou_theta: float = 0.15             # mean reversion per day
    season_amp: float = 0.25
    season_period: float = 90.0
    price_min: float = 2.0

    # --- weather: states calm, fair, strong, storm ---
    weather_states: tuple = ("calm", "fair", "strong", "storm")
    weather_speed: tuple = (0.7, 1.0, 1.2, 0.6)
    weather_trans: tuple = ((0.60, 0.30, 0.08, 0.02), (0.15, 0.65, 0.18, 0.02), (0.05, 0.30, 0.60, 0.05), (0.05, 0.30, 0.35, 0.30))  # row = from-state, Markov chain per zone per day
    weather_start: tuple = (0.2, 0.5, 0.2, 0.1)
    forecast_acc: float = 0.85
    storm_dmg_min: int = 6             # hull damage per storm day at sea
    storm_dmg_max: int = 18
    storm_sink_hull: int = 20          # storms can sink only if hull <= this when the agent sailed/continued/diverted

    # --- events (rates per day) ---
    closure_rate: float = 1 / 25
    closure_days: tuple = (8, 15)
    closure_reopen_boost: float = 0.40
    closure_reopen_days: int = 10
    boom_rate: float = 1 / 15
    boom_size: tuple = (0.40, 0.80)
    boom_days: tuple = (10, 20)
    glut_rate: float = 1 / 15
    glut_size: tuple = (0.30, 0.50)
    glut_half_life: float = 5.0
    surge_rate: float = 1 / 30
    surge_days: int = 10
    surge_mult: float = 3.0
    surge_announce: tuple = (1, 2)

    # --- actors ---
    n_rivals: int = 2
    rival_qty: int = 80
    rival_glut_per_10: float = 0.015   # same depth rule as the player
    rival_glut_half_life: float = 5.0
    n_patrols: int = 3
    patrol_stay: float = 0.8           # prob a patrol stays in its zone each day
    encounter_hazard: float = 0.05     # per patrol per day in the player's zone
    patrol_strength: tuple = (0.8, 1.4)

    # --- encounters ---
    toll_frac: float = 0.10            # of cargo value at ref prices (min toll_min)
    toll_min: float = 40.0
    fight_hull: int = 25
    fight_cargo_frac: float = 0.5
    bounty: float = 120.0
    loss_cap: float = 0.25             # no single roll may cost > 25% of NW
    p_win_base: float = 0.50
    p_flee_base: float = 0.55

    # --- scoring ---
    liquidation: float = 0.8
    upgrade_resale: float = 0.5

    # --- observation ---
    max_news: int = 6
    max_threats: int = 4
    obs_max_chars: int = 6000

    def hash(self) -> str:
        blob = json.dumps(asdict(self), sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


DEFAULT = Config()
