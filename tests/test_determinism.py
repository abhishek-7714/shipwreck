"""Golden determinism: same seed + same action list -> identical observation hash sequence (decision §3, §4)."""
import os
import pathlib
import re
import subprocess
import sys
import unittest

from _helpers import GreedyishPolicy, RandomPolicy, load_engine, obs_hash, run_episode

ROOT = pathlib.Path(__file__).resolve().parents[1] / "tradewinds"
ENGINE_FILES = ["config", "rng", "worldgen", "economy", "weather", "actors", "events", "encounter", "engine", "observe"]


class TestDeterminism(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_engine()

    def test_engine_version(self):
        self.assertEqual(self.engine.ENGINE_VERSION, "tw-1.0")

    def test_same_seed_same_actions_same_hashes(self):
        for seed in (0, 1, 2):
            a = run_episode(self.engine, seed, RandomPolicy(seed))
            b = run_episode(self.engine, seed, None, actions=a["actions"])
            self.assertEqual(a["hashes"], b["hashes"], f"seed {seed}: trajectory differs on replay")
            self.assertEqual(a["nw"], b["nw"])

    def test_reset_is_pure(self):
        for seed in (3, 4):
            e1, e2 = self.engine.Env(seed), self.engine.Env(seed)
            self.assertEqual(obs_hash(e1.reset()), obs_hash(e2.reset()))

    def test_no_shared_state_between_envs(self):
        """Interleaving two envs must give the same result as running each alone (no module-level RNG/state)."""
        solo = run_episode(self.engine, 5, GreedyishPolicy())
        e1, e2 = self.engine.Env(5), self.engine.Env(6)
        o1, _ = e1.reset(), e2.reset()
        pol, pol2 = GreedyishPolicy(), RandomPolicy(6)
        hashes, o2 = [obs_hash(o1)], e2.reset()
        while not e1.done():
            o1 = e1.step(pol.act(o1))
            hashes.append(obs_hash(o1))
            if not e2.done():
                o2 = e2.step(pol2.act(o2))
        self.assertEqual(hashes, solo["hashes"])

    def test_cross_process_hashseed(self):
        """Leader V-A3 item: the same episodes in separate processes with different PYTHONHASHSEED must give identical
        observation hashes (catches builtin hash() on str and set/dict iteration order leaking into output)."""
        script = (
            "import sys, json, hashlib; sys.path.insert(0, %r)\n"
            "from _helpers import RandomPolicy, GreedyishPolicy, run_episode, load_engine\n"
            "eng = load_engine(); out = []\n"
            "for seed in (0, 1, 2):\n"
            "    for pol in (RandomPolicy(seed), GreedyishPolicy()):\n"
            "        r = run_episode(eng, seed, pol)\n"
            "        out.append([r['hashes'], r['nw'], json.dumps(r['env'].exogenous_log(), sort_keys=True)])\n"
            "print(hashlib.sha256(json.dumps(out).encode()).hexdigest())\n"
        ) % str(pathlib.Path(__file__).resolve().parent)
        digests = []
        for hs in ("0", "1", "12345"):
            env = dict(os.environ, PYTHONHASHSEED=hs)
            res = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True,
                                 cwd=str(ROOT.parent), timeout=600)
            self.assertEqual(res.returncode, 0, res.stderr[-2000:])
            digests.append(res.stdout.strip())
        self.assertEqual(len(set(digests)), 1, f"obs hashes differ across PYTHONHASHSEED: {digests}")

    def test_env_config_property_and_log_hash(self):
        """Leader ruling: Env exposes a public .config with .hash(); the runner header must record it (not 'default')."""
        env = self.engine.Env(0)
        self.assertTrue(hasattr(env, "config") and callable(getattr(env.config, "hash", None)), "Env.config.hash missing")
        from tradewinds.config import DEFAULT
        self.assertEqual(env.config.hash(), DEFAULT.hash())
        try:
            from tradewinds.runner import run_episode as runner_episode
            from tradewinds.baselines import make
        except ImportError as e:
            self.skipTest(f"runner/baselines not importable: {e}")
        import tempfile, json
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "0.jsonl"
            runner_episode(make("donothing", 0), 0, path)
            header = json.loads(path.read_text().splitlines()[0])
        self.assertEqual(header["config_hash"], DEFAULT.hash(), "runner header config_hash is not the Env config hash")

    def test_different_seeds_differ(self):
        self.assertNotEqual(obs_hash(self.engine.Env(0).reset()), obs_hash(self.engine.Env(1).reset()))

    def test_rng_api(self):
        from tradewinds import rng
        x = rng.u(7, "weather", "Z1", 3)
        self.assertTrue(0.0 <= x < 1.0)
        self.assertEqual(x, rng.u(7, "weather", "Z1", 3))
        self.assertNotEqual(x, rng.u(7, "weather", "Z1", 4))
        self.assertNotEqual(x, rng.u(8, "weather", "Z1", 3))
        r = rng.rng(7, "map")
        self.assertEqual(r.random(), rng.rng(7, "map").random())

    def test_engine_source_has_no_global_rng_clock_or_env(self):
        """Contract: no module-level RNG, no time or os.environ reads, stdlib only (no numpy)."""
        bad = [
            (re.compile(r"\brandom\.(random|randint|randrange|choice|choices|uniform|shuffle|seed|gauss|sample)\("), "global random"),
            (re.compile(r"^\s*(import time|from time |import datetime|from datetime )", re.M), "clock import"),
            (re.compile(r"os\.environ|os\.getenv"), "env read"),
            (re.compile(r"^\s*(import numpy|from numpy)", re.M), "numpy"),
            (re.compile(r"(?<!def )(?<![\w.])hash\("), "builtin hash() is salted per process"),
        ]
        problems = []
        for name in ENGINE_FILES:
            p = ROOT / f"{name}.py"
            if not p.exists():
                continue
            src = p.read_text()
            for rx, why in bad:
                for m in rx.finditer(src):
                    line = src.count("\n", 0, m.start()) + 1
                    problems.append(f"{p.name}:{line} {why}: {m.group(0).strip()}")
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
