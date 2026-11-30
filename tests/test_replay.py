"""Replay: run -> JSONL log (contract format) -> tradewinds.runner.replay -> same NW; tampering is detected."""
import json
import pathlib
import tempfile
import unittest

from _helpers import RandomPolicy, load_engine, obs_hash


def write_log(engine, seed, policy, path, agent="verifier-random"):
    env = engine.Env(seed)
    obs = env.reset()
    lines = [{"type": "header", "seed": seed, "engine_version": engine.ENGINE_VERSION, "agent": agent,
              "config_hash": "verifier"}]
    i = 0
    while not env.done():
        a = policy.act(obs)
        obs = env.step(a)
        lines.append({"type": "step", "i": i, "obs_hash": obs_hash(obs), "action": a,
                      "result_ok": bool((obs.get("last_action_result") or {}).get("ok", True))})
        i += 1
    lines.append({"type": "final", "net_worth": env.net_worth(), "info": env.info(), "usage": {}})
    path.write_text("\n".join(json.dumps(x, sort_keys=True) for x in lines) + "\n")
    return env.net_worth(), lines


class TestReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_engine()
        try:
            from tradewinds.runner import replay
        except ImportError as e:
            raise unittest.SkipTest(f"tradewinds.runner.replay not importable yet: {e}")
        cls.replay = staticmethod(replay)
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_replay_reproduces_net_worth(self):
        for seed in (0, 1, 2):
            p = pathlib.Path(self.tmp.name) / f"{seed}.jsonl"
            nw, _ = write_log(self.engine, seed, RandomPolicy(seed), p)
            ok, final = self.replay(str(p))
            self.assertTrue(ok, f"seed {seed}: replay reported mismatch on an untouched log")
            self.assertEqual(final, nw)

    def test_replay_detects_tampered_action(self):
        p = pathlib.Path(self.tmp.name) / "tampered.jsonl"
        _, lines = write_log(self.engine, 3, RandomPolicy(3), p)
        steps = [k for k, x in enumerate(lines) if x["type"] == "step"]
        self.assertGreater(len(steps), 3)
        k = steps[len(steps) // 2]
        lines[k]["action"] = {"action": "wait", "days": 3} if lines[k]["action"].get("action") != "wait" \
            else {"action": "wait", "days": 1 if lines[k]["action"].get("days") != 1 else 2}
        p.write_text("\n".join(json.dumps(x, sort_keys=True) for x in lines) + "\n")
        ok, _ = self.replay(str(p))
        self.assertFalse(ok, "replay accepted a log whose actions no longer match the recorded obs hashes")

    def test_replay_rejects_wrong_engine_version(self):
        p = pathlib.Path(self.tmp.name) / "ver.jsonl"
        _, lines = write_log(self.engine, 4, RandomPolicy(4), p)
        lines[0]["engine_version"] = "tw-0.0"
        p.write_text("\n".join(json.dumps(x, sort_keys=True) for x in lines) + "\n")
        ok, _ = self.replay(str(p))
        self.assertFalse(ok, "replay must refuse a log from a different engine_version")


if __name__ == "__main__":
    unittest.main()
