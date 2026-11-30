"""Fuzz + contract invariants: 200 seeds of random play (decision §2, §4; PLAN contract)."""
import json
import math
import unittest

from _helpers import HORIZON, OBS_CHAR_CAP, RandomPolicy, load_engine, run_episode

REQUIRED_OBS_KEYS = {"day", "days_left", "gold", "ship", "cargo", "location", "here_prices", "known_prices",
                     "routes_from_here", "weather", "threats", "news", "interrupt", "last_action_result",
                     "legal_actions", "notes", "ref_prices"}
SHIP_KEYS = {"hull", "hold_used", "hold_max", "upgraded", "wage_per_day"}
LIQ = 0.8
LOSS_CAP = 0.25
ROUND_TOL = 0.51  # obs may round gold to whole coins


def cargo_value(obs):
    ref = obs["ref_prices"]
    return sum(c["qty"] * LIQ * ref[g] for g, c in (obs.get("cargo") or {}).items())


class Invariants:
    def __init__(self, tc, seed):
        self.tc, self.seed, self.encounters = tc, seed, 0

    def check_obs(self, obs, where):
        tc, s = self.tc, f"seed {self.seed} {where} day {obs.get('day')}"
        tc.assertLessEqual(len(json.dumps(obs)), OBS_CHAR_CAP, f"{s}: observation over {OBS_CHAR_CAP} chars")
        missing = REQUIRED_OBS_KEYS - set(obs)
        tc.assertFalse(missing, f"{s}: obs missing keys {missing}")
        tc.assertFalse(SHIP_KEYS - set(obs["ship"]), f"{s}: ship missing keys")
        tc.assertGreaterEqual(obs["gold"], 0, f"{s}: negative gold")
        hull = obs["ship"]["hull"]
        tc.assertTrue(0 <= hull <= 100, f"{s}: hull {hull} out of range")
        for g, c in (obs.get("cargo") or {}).items():
            tc.assertGreaterEqual(c["qty"], 0, f"{s}: negative cargo {g}")
        tc.assertLessEqual(obs["ship"]["hold_used"], obs["ship"]["hold_max"], f"{s}: hold over capacity")
        tc.assertLessEqual(obs["day"], HORIZON, f"{s}: past horizon")
        tc.assertIsInstance(obs["legal_actions"], dict, f"{s}: legal_actions must be a dict (PLAN contract)")
        for port, goods in (obs.get("known_prices") or {}).items():
            for g, q in goods.items():
                tc.assertTrue({"bid", "ask", "age_days"} <= set(q), f"{s}: quote {port}/{g} missing fields")
                tc.assertGreaterEqual(q["age_days"], 0)
                tc.assertLessEqual(q["bid"], q["ask"], f"{s}: bid > ask at {port}/{g}")

    def on_step(self, env, prev, action, obs):
        self.check_obs(obs, f"after {action.get('action')}")
        nw = env.net_worth()
        self.tc.assertTrue(math.isfinite(nw) and nw >= 0, f"seed {self.seed}: bad net worth {nw}")
        enc = prev.get("encounter")
        if enc and action.get("action") == "respond":
            self.check_loss_cap(env, prev, enc, action, obs)
        self.check_sink_was_flagged(env, prev, action)

    def check_loss_cap(self, env, prev, enc, action, obs):
        """decision §2: no single roll may cost more than 25% of current net worth.
        Declared check on the offered terms, plus a realized check on the next observation."""
        self.encounters += 1
        s = f"seed {self.seed} day {prev['day']}"
        nw_before = prev["gold"] + cargo_value(prev) + self._upgrade_term(prev)
        tc = self.tc
        tc.assertTrue({"patrol_id", "p_win", "p_flee", "toll", "fight_loss"} <= set(enc), f"{s}: encounter fields")
        tc.assertTrue(0 <= enc["p_win"] <= 1 and 0 <= enc["p_flee"] <= 1, f"{s}: odds out of [0,1]")
        cap = LOSS_CAP * nw_before + 1e-6
        tc.assertLessEqual(enc["toll"], cap, f"{s}: toll {enc['toll']} > 25% of NW {nw_before:.1f}")
        cargo_loss = enc["fight_loss"].get("cargo_frac", 0) * cargo_value(prev)
        tc.assertLessEqual(cargo_loss, cap, f"{s}: fight cargo loss {cargo_loss:.1f} > 25% of NW {nw_before:.1f}")
        # leader ruling 3: a lost fight may sink the ship only if the observation flags it (sinks=true iff hull<=40)
        would_sink = prev["ship"]["hull"] + enc["fight_loss"].get("hull", 0) <= 0
        tc.assertEqual(bool(enc["fight_loss"].get("sinks")), would_sink,
                       f"{s}: fight_loss.sinks={enc['fight_loss'].get('sinks')} but hull {prev['ship']['hull']} "
                       f"+ {enc['fight_loss'].get('hull')} {'<=' if would_sink else '>'} 0")
        if enc["fight_loss"].get("sinks") and prev["gold"] >= enc["toll"]:
            tc.assertIn("pay", prev["legal_actions"].get("respond", []), f"{s}: sinking fight offered without 'pay'")
        # realized: NW drop between the two observations, minus wages for the elapsed time
        info = env.info()
        if not info.get("sunk"):
            elapsed = obs["day"] - prev["day"]
            wages = prev["ship"]["wage_per_day"] * max(elapsed, 0)
            nw_after = obs["gold"] + cargo_value(obs) + self._upgrade_term(obs)
            tc.assertGreaterEqual(nw_after, nw_before - cap - wages - ROUND_TOL,
                                  f"{s}: respond {action['choice']} dropped NW {nw_before:.1f} -> {nw_after:.1f}")

    def check_sink_was_flagged(self, env, prev, action):
        """leader ruling 3: a single roll may sink the ship only if the preceding observation flagged it:
        encounter.fight_loss.sinks (and the agent chose fight/flee), or ship.storm_can_sink."""
        if not env.info().get("sunk") or getattr(self, "_sunk_seen", False):
            return
        self._sunk_seen = True
        enc = prev.get("encounter") or {}
        by_fight = bool((enc.get("fight_loss") or {}).get("sinks")) and action.get("action") == "respond" \
            and action.get("choice") in ("fight", "flee")
        by_storm = bool(prev["ship"].get("storm_can_sink"))
        self.tc.assertTrue(by_fight or by_storm,
                           f"seed {self.seed} day {prev['day']}: ship sank after {action} with no prior flag "
                           f"(hull {prev['ship']['hull']}, fight_loss.sinks={(enc.get('fight_loss') or {}).get('sinks')}, "
                           f"storm_can_sink={prev['ship'].get('storm_can_sink')})")

    @staticmethod
    def _upgrade_term(obs):
        return 0.0  # resale term is constant across one roll, so it cancels in the cap check


class TestFuzz(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_engine()

    def test_random_play_200_seeds(self):
        total_enc = 0
        for seed in range(200):
            inv = Invariants(self, seed)
            env = self.engine.Env(seed)
            inv.check_obs(env.reset(), "reset")
            r = run_episode(self.engine, seed, RandomPolicy(seed), on_step=inv.on_step)
            info = r["info"]
            self.assertTrue(r["env"].done())
            self.assertLessEqual(info["day"], HORIZON, f"seed {seed}: ended after day {HORIZON}")
            if not (info.get("sunk") or info.get("bankrupt")):
                self.assertEqual(info["day"], HORIZON, f"seed {seed}: ended early on day {info['day']} without sinking/bankruptcy")
            if info.get("sunk"):
                # decision §4: if the ship sinks, NW = gold on hand, floored at 0 (no cargo, no upgrade resale)
                self.assertAlmostEqual(r["nw"], max(0.0, r["obs"]["gold"]), delta=ROUND_TOL, msg=f"seed {seed}: sunk NW")
            total_enc += inv.encounters
        self.assertGreater(total_enc, 0, "200 random episodes produced no encounter: the loss-cap check never ran")

    def test_invalid_actions_never_raise_and_cost_one_day(self):
        env = self.engine.Env(11)
        obs = env.reset()
        for bad in ({}, {"action": "fly"}, {"action": "sail", "to": "Atlantis"}, {"action": "wait", "days": -3},
                    {"action": "trade", "orders": [{"side": "buy", "good": "spice", "qty": 10 ** 9}]},
                    {"action": "trade", "orders": [{"side": "sell", "good": "x", "qty": 1}] * 5},
                    {"action": "respond", "choice": "fight"}, "not a dict", None):
            if env.done():
                break
            day = obs["day"]
            obs = env.step(bad)
            self.assertFalse(obs["last_action_result"]["ok"], f"{bad!r} was accepted")
            if obs["location"].get("at_port") and not obs.get("encounter"):
                self.assertAlmostEqual(obs["day"] - day, 1.0, msg=f"{bad!r} did not cost exactly 1 day")
        self.assertGreaterEqual(env.info()["invalid_actions"], 1)

    def test_liquidation_formula(self):
        """decision §4: NW = gold + sum(qty * 0.8 * ref_price) + 0.5 * upgrade_cost * upgraded."""
        env = self.engine.Env(12)
        obs = env.reset()
        self.assertAlmostEqual(env.net_worth(), obs["gold"] + cargo_value(obs), delta=ROUND_TOL)
        buy = (obs["legal_actions"].get("trade") or {}).get("buy") or []
        if buy:
            obs = env.step({"action": "trade", "orders": [{"side": "buy", "good": buy[0], "qty": 5}]})
            self.assertTrue(obs["last_action_result"]["ok"], obs["last_action_result"])
            self.assertAlmostEqual(env.net_worth(), obs["gold"] + cargo_value(obs), delta=ROUND_TOL)

    def test_liquidation_with_upgrade(self):
        """decision §4 upgrade term: +0.5 x upgrade_cost when upgraded (random play never reaches 1,500 gold)."""
        from dataclasses import replace
        from tradewinds.config import DEFAULT
        env = self.engine.Env(12, replace(DEFAULT, start_gold=5000.0))
        obs = env.reset()
        self.assertTrue(obs["legal_actions"].get("upgrade"), "upgrade not legal with 5,000 gold in port")
        obs = env.step({"action": "upgrade"})
        self.assertTrue(obs["last_action_result"]["ok"], obs["last_action_result"])
        self.assertTrue(obs["ship"]["upgraded"])
        expect = obs["gold"] + cargo_value(obs) + DEFAULT.upgrade_resale * DEFAULT.upgrade_cost - obs.get("debt", 0)
        self.assertAlmostEqual(env.net_worth(), expect, delta=ROUND_TOL)

    def test_notes_persist(self):
        env = self.engine.Env(13)
        env.reset()
        obs = env.step({"action": "wait", "days": 1, "notes": "plan: verifier note"})
        self.assertEqual(obs["notes"], "plan: verifier note")


if __name__ == "__main__":
    unittest.main()
