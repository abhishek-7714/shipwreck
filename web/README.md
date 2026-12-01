# Shipwreck: the web game

A standalone, deployable web version of the Shipwreck benchmark, so humans can play the same map the AI models played
and land on the same scale. **This folder is independent of the rest of the repo:** it carries a frozen copy of the
engine (`server/shipwreck_engine/`) and a snapshot of the leaderboard (`data/`), so you can deploy it on its own and
changes to the benchmark code can't break it.

```bash
cd web
pip install -r requirements.txt
uvicorn server.app:app --reload          # http://localhost:8000
# or
docker build -t shipwreck-web . && docker run -p 8000:8000 -v shipwreck-data:/data shipwreck-web
```

| Path | What it is |
|---|---|
| `static/` | The frontend: plain HTML, CSS and JS, no build step |
| `server/app.py` | FastAPI backend. Rebuilds each game from (seed, moves) on the real engine; verifies and saves finished games |
| `server/shipwreck_engine/` | Frozen copy of the benchmark engine (see `SYNCED` for the source commit) |
| `data/` | Leaderboard and baseline-score snapshot shown on the start and end screens |
| `sync.sh` | Run deliberately to refresh the engine copy and leaderboard snapshot from the main repo |

Human games are saved as JSONL in `SHIPWRECK_DATA` (default `web/runs/`), in the same log format as model runs, so they
can be replayed and scored by the main benchmark too. Status: working prototype; the UI is due for a redesign.
