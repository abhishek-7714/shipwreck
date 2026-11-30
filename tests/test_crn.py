"""CRN invariance: any policy on the same seed sees a byte-identical exogenous world (decision §3, §4)."""
import json
import unittest

from _helpers import GreedyishPolicy, IdlePolicy, RandomPolicy, load_engine, run_episode


def dump(log):
    return json.dumps(log, sort_keys=True)


class TestCRN(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_engine()

    def test_exogenous_log_identical_across_policies(self):
        for seed in range(6):
            logs = {
                name: dump(run_episode(self.engine, seed, pol)["env"].exogenous_log())
                for name, pol in (("random", RandomPolicy(seed)), ("greedy", GreedyishPolicy()), ("idle", IdlePolicy()))
            }
            self.assertEqual(logs["random"], logs["greedy"], f"seed {seed}: random vs greedy exogenous log differs")
            self.assertEqual(logs["random"], logs["idle"], f"seed {seed}: random vs idle exogenous log differs")

    def test_exogenous_log_precomputed_at_reset(self):
        """decision §3: base layer, rival itineraries, weather and events are precomputed at reset, so the log
        must not grow or change with play (a lazily built log can hide action-dependent draws)."""
        for seed in (0, 1):
            env = self.engine.Env(seed)
            env.reset()
            at_reset = dump(env.exogenous_log())
            end = run_episode(self.engine, seed, RandomPolicy(seed))["env"].exogenous_log()
            self.assertEqual(at_reset, dump(end), f"seed {seed}: exogenous log at reset != after episode")

    def test_exogenous_log_covers_all_movers(self):
        env = self.engine.Env(0)
        env.reset()
        log = env.exogenous_log()
        self.assertTrue(log, "exogenous_log is empty")
        text = dump(log).lower()
        for kind in ("weather", "event", "rival", "patrol", "price"):
            self.assertIn(kind, text, f"exogenous_log has no '{kind}' entries")

    def test_exogenous_log_differs_by_seed(self):
        logs = []
        for seed in (0, 1):
            env = self.engine.Env(seed)
            env.reset()
            logs.append(dump(env.exogenous_log()))
        self.assertNotEqual(logs[0], logs[1])

    def test_true_observation_has_fresh_quotes_for_all_ports(self):
        env = self.engine.Env(0)
        obs = env.reset()
        tob = env.true_observation()
        self.assertEqual(set(tob) - {"known_prices"}, set(obs) - {"known_prices"}, "true_observation keys differ")
        kp = tob["known_prices"]
        self.assertEqual(len(kp), 10, "true_observation must quote all 10 ports")
        for port, goods in kp.items():
            for g, q in goods.items():
                self.assertEqual(q["age_days"], 0, f"{port}/{g} not fresh")


if __name__ == "__main__":
    unittest.main()
