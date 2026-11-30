"""Smoke helper: play N live decisions for one agent spec on seed 3000 and print each action.
Usage: uv run python -u build/one_call.py <agent-spec> <effort> <n>"""
import json
import sys
import time

from tradewinds.engine import Env
from tradewinds.runner import make_agent

env = Env(3000)
obs = env.reset()
ag = make_agent(sys.argv[1], 3000, effort=sys.argv[2])
for i in range(int(sys.argv[3])):
    t = time.time()
    a = ag.act(obs)
    obs = env.step(a)
    r = obs["last_action_result"]
    print(i, round(time.time() - t, 1), "s", json.dumps(a)[:160], "| ok" if r["ok"] else "| INVALID " + r["msg"], flush=True)
print(json.dumps(ag.usage()), flush=True)
