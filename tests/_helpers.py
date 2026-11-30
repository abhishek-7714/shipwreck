"""Shared helpers for the verifier tests. Written against build/PLAN.md (contract), not the implementation.

The test policies here are deliberately independent of tradewinds.baselines, so engine tests do not depend on
Builder B's code. They read only the observation dict, the same way any agent must.
"""
import hashlib
import json
import random
import unittest

HORIZON = 150
OBS_CHAR_CAP = 6000
MAX_STEPS = 5000  # far above the ~100-250 decisions expected; hitting it means the engine stalls


def load_engine():
    try:
        from tradewinds import engine  # noqa
    except ImportError as e:  # engine not built yet (V0 runs before A3)
        raise unittest.SkipTest(f"tradewinds.engine not importable yet: {e}")
    return engine


def obs_hash(obs):
    return hashlib.sha256(json.dumps(obs, sort_keys=True).encode()).hexdigest()


def candidate_actions(obs, rnd=None):
    """Every action the contract's legal_actions dict allows, with plausible arguments."""
    rnd = rnd or random.Random(0)
    la = obs.get("legal_actions") or {}
    cargo = obs.get("cargo") or {}
    out = []
    trade = la.get("trade") or {}
    for g in trade.get("sell", []):
        q = int((cargo.get(g) or {}).get("qty", 1)) or 1
        out.append({"action": "trade", "orders": [{"side": "sell", "good": g, "qty": q}]})
    for g in trade.get("buy", []):
        out.append({"action": "trade", "orders": [{"side": "buy", "good": g, "qty": rnd.randint(1, 30)}]})
    for p in la.get("sail", []):
        out.append({"action": "sail", "to": p})
    for p in la.get("divert", []):
        out.append({"action": "divert", "to": p})
    if la.get("continue"):
        out.append({"action": "continue"})
    for p in la.get("buy_info", []):
        out.append({"action": "buy_info", "port": p})
    rep = la.get("repair")
    if isinstance(rep, (int, float)) and not isinstance(rep, bool) and rep >= 1:
        out.append({"action": "repair", "hull": rnd.randint(1, int(rep))})
    if la.get("upgrade"):
        out.append({"action": "upgrade"})
    if la.get("wait"):
        out.append({"action": "wait", "days": rnd.randint(1, 3)})
    for c in la.get("respond", []):
        out.append({"action": "respond", "choice": c})
    return out


class RandomPolicy:
    def __init__(self, seed):
        self.rnd = random.Random(f"verifier-random-{seed}")

    def act(self, obs):
        cands = candidate_actions(obs, self.rnd)
        return self.rnd.choice(cands) if cands else {"action": "wait", "days": 1}


class GreedyishPolicy:
    """Deterministic, trade-heavy policy. Only purpose: behave very differently from RandomPolicy."""

    def act(self, obs):
        la = obs.get("legal_actions") or {}
        if la.get("respond"):
            return {"action": "respond", "choice": "fight" if "fight" in la["respond"] else la["respond"][0]}
        if la.get("continue"):
            return {"action": "continue"}
        trade = la.get("trade") or {}
        cargo = obs.get("cargo") or {}
        sells = [g for g in trade.get("sell", []) if (cargo.get(g) or {}).get("qty", 0) > 0]
        if sells:
            g = sells[0]
            return {"action": "trade", "orders": [{"side": "sell", "good": g, "qty": int(cargo[g]["qty"])}]}
        here = obs.get("here_prices") or {}
        buys = [g for g in trade.get("buy", []) if g in here]
        ship = obs.get("ship") or {}
        free = int(ship.get("hold_max", 0) - ship.get("hold_used", 0))
        if buys and free > 0 and not cargo:
            g = min(buys, key=lambda x: here[x].get("ask", 1e9))
            qty = min(free, int(obs.get("gold", 0) * 0.8 // max(here[g].get("ask", 1e9), 1)))
            if qty > 0:
                return {"action": "trade", "orders": [{"side": "buy", "good": g, "qty": qty}]}
        if la.get("sail"):
            return {"action": "sail", "to": sorted(la["sail"])[0]}
        return {"action": "wait", "days": 1}


class IdlePolicy:
    def act(self, obs):
        la = obs.get("legal_actions") or {}
        if la.get("respond"):
            return {"action": "respond", "choice": "pay" if "pay" in la["respond"] else la["respond"][0]}
        if la.get("continue"):
            return {"action": "continue"}
        return {"action": "wait", "days": 5}


def run_episode(engine, seed, policy, actions=None, on_step=None):
    """Run one episode. If `actions` is given, replay that list instead of asking the policy.
    Returns dict(hashes, actions, nw, info, env)."""
    env = engine.Env(seed)
    obs = env.reset()
    hashes, taken = [obs_hash(obs)], []
    i = 0
    while not env.done():
        if i >= MAX_STEPS:
            raise AssertionError(f"seed {seed}: no termination after {MAX_STEPS} steps (day {env.info().get('day')})")
        a = actions[i] if actions is not None else policy.act(obs)
        prev = obs
        obs = env.step(a)
        if on_step:
            on_step(env, prev, a, obs)
        hashes.append(obs_hash(obs))
        taken.append(a)
        i += 1
        if actions is not None and i >= len(actions):
            break
    return {"hashes": hashes, "actions": taken, "nw": env.net_worth(), "info": env.info(), "env": env, "obs": obs}
