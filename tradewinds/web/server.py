"""Shipwreck web app: humans play the exact benchmark engine in the browser.

The server is stateless about games: the browser sends (seed, actions so far) and the server replays them on the
real engine (deterministic, so the state is exact), with an in-memory prefix cache so each move costs one step.
Finished games are re-verified by a full replay and saved in the same JSONL log format as model runs.

Run locally:  uv run uvicorn tradewinds.web.server:app --reload
Data dir:     SHIPWRECK_DATA (default runs/web)
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import pathlib
import statistics
import time
import uuid
from collections import OrderedDict

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..engine import ENGINE_VERSION, Env
from ..report import ROOT, _baselines
from ..runner import obs_hash

STATIC = pathlib.Path(__file__).with_name("static")
DATA = pathlib.Path(os.environ.get("SHIPWRECK_DATA", ROOT / "runs" / "web"))
SEEDS = {3000: "Leaderboard map (the AIs played it)", 3001: "Learning-test map"}
MAX_ACTIONS = 600

app = FastAPI(title="Shipwreck", docs_url=None, redoc_url=None)
_cache: OrderedDict = OrderedDict()  # (seed, digest of actions) -> Env after those actions


def _digest(actions) -> str:
    return hashlib.sha256(json.dumps(actions, sort_keys=True).encode()).hexdigest()


def _env_after(seed: int, actions: list) -> Env:
    """Rebuild the game after `actions`, reusing the longest cached prefix."""
    if seed not in SEEDS:
        raise HTTPException(400, "unknown map")
    if len(actions) > MAX_ACTIONS:
        raise HTTPException(400, "too many actions")
    for n in range(len(actions), -1, -1):
        key = (seed, _digest(actions[:n]))
        if key in _cache:
            env = copy.deepcopy(_cache[key])
            _cache.move_to_end(key)
            break
    else:
        n, env = 0, Env(seed)
        env.reset()
    for i in range(n, len(actions)):
        if env.done():
            raise HTTPException(400, "the game is already over")
        env.step(actions[i])
        _cache[(seed, _digest(actions[: i + 1]))] = copy.deepcopy(env)
    while len(_cache) > 400:
        _cache.popitem(last=False)
    return env


def _view(env: Env) -> dict:
    from ..observe import build  # the same observation the models get
    obs = build(env)
    return {"obs": obs, "done": env.done(), "net_worth": round(env.net_worth(), 2), "info": env.info()}


class GameIn(BaseModel):
    seed: int = 3000
    actions: list = Field(default_factory=list)


class FinishIn(GameIn):
    name: str = Field("anonymous", max_length=24)
    secs: list = Field(default_factory=list)  # seconds the player spent on each decision


@app.get("/api/maps")
def maps():
    return [{"seed": s, "label": l} for s, l in SEEDS.items()]


@app.get("/api/map/{seed}")
def world_map(seed: int):
    if seed not in SEEDS:
        raise HTTPException(404)
    w = Env(seed).world
    return {"ports": [{"name": p, "zone": z} for p, z in zip(w.ports, w.zones)],
            "edges": [{"a": a, "b": b, **e} for (a, b), e in w.edges.items()], "zones": w.zone_names,
            "goods": w.goods}


@app.post("/api/state")
def state(g: GameIn):
    return _view(_env_after(g.seed, g.actions))


def _score(seed: int, nw: float) -> float:
    cache_p = ROOT / "results" / "baselines-cache.json"
    cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
    b = _baselines(seed, cache)
    return (nw - b["random"]) / (b["greedy"] - b["random"])


@app.post("/api/finish")
def finish(f: FinishIn):
    env = Env(f.seed)
    obs = env.reset()  # full verification replay, written in the standard log format
    name = "".join(ch for ch in f.name if ch.isalnum() or ch in " -_").strip()[:24] or "anonymous"
    lines = [{"type": "header", "seed": f.seed, "engine_version": ENGINE_VERSION, "agent": "human:web",
              "provider": "human", "model": "human (web)", "player": name, "config_hash": env.config.hash(),
              "started_at": time.time() - sum(float(s) for s in f.secs[: len(f.actions)])}]
    for i, a in enumerate(f.actions):
        if env.done():
            raise HTTPException(400, "actions continue after the game ended")
        obs = env.step(a)
        lines.append({"type": "step", "i": i, "obs_hash": obs_hash(obs), "action": a, "nw": env.net_worth(),
                      "result_ok": bool(obs["last_action_result"].get("ok", True)),
                      "secs": round(float(f.secs[i]), 2) if i < len(f.secs) else None})
    if not env.done():
        raise HTTPException(400, "the game is not over yet")
    nw = env.net_worth()
    info = dict(env.info(), harness_failure=None)
    lines.append({"type": "final", "net_worth": nw, "info": info, "usage": {"calls": len(f.actions)},
                  "wall_secs": round(sum(float(s) for s in f.secs), 1)})
    gid = uuid.uuid4().hex[:12]
    out = DATA / str(f.seed) / f"{gid}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in lines))
    s = _score(f.seed, nw)
    board = leaderboard(f.seed)
    better = sum(1 for r in board["ais"] if r["S"] > s)
    return {"id": gid, "net_worth": round(nw, 2), "S": round(s, 3), "info": info,
            "minutes": round(sum(float(x) for x in f.secs) / 60, 1),
            "beats": [r["name"] for r in board["ais"] if r["S"] < s], "rank_vs_ais": better + 1,
            "ais": len(board["ais"]), "models": sum(1 for r in board["ais"] if r["kind"] == "model")}


@app.get("/api/leaderboard/{seed}")
def leaderboard(seed: int):
    ais = []
    lb = ROOT / "results" / "leaderboard.json"
    if lb.exists() and seed == 3000:
        for r in json.loads(lb.read_text())["rows"]:
            ais.append({"name": r["name"], "S": round(r["S"], 3), "nw": round(r["nw"]), "kind": r["kind"],
                        "minutes": r.get("minutes"), "outcome": r.get("note") or r.get("outcome", "")})
    humans = []
    for p in sorted((DATA / str(seed)).glob("*.jsonl")):
        lines = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
        fin = lines[-1]
        humans.append({"name": lines[0].get("player", "anonymous"), "S": round(_score(seed, fin["net_worth"]), 3),
                       "nw": round(fin["net_worth"]), "minutes": round((fin.get("wall_secs") or 0) / 60, 1),
                       "outcome": "bankrupt" if fin["info"]["bankrupt"] else "sank" if fin["info"]["sunk"] else "survived"})
    humans.sort(key=lambda h: -h["S"])
    return {"seed": seed, "ais": ais, "humans": humans[:50], "human_games": len(humans),
            "human_median_S": round(statistics.median(h["S"] for h in humans), 3) if humans else None}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
