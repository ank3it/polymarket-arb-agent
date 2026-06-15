# Arb findings dashboard (memory-store backed)

A tiny always-on dashboard that reads the arbitrage findings the managed agent writes
to its **Claude memory store** each run. The Anthropic API key stays **server-side**
(env var); the browser only talks to this app's same-origin `/api/*`.

```
memory store (source of truth, versioned per run)
      │  Anthropic memory API (key server-side)
      ▼
  this FastAPI app  ──serves──▶  index.html (metrics · trend · by-strategy · ticket table)
```

## Run locally

```bash
cd dashboard
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...           # key with managed-agents (memory) access
export MEMSTORE_ID=memstore_016rpC4mSq1R43NY3skQoVR6
uvicorn app:app --host 0.0.0.0 --port 8000
# open http://localhost:8000
```

## Endpoints

- `GET /` — the dashboard page.
- `GET /api/findings` — latest run (reads memory `/latest.json`).
- `GET /api/history` — per-run totals (reads `/findings/*.json`) for the trend line.

## Deploy (any host)

Set the two env vars (`ANTHROPIC_API_KEY`, `MEMSTORE_ID`) as **secrets** on your host
(Render, Fly, Railway, a VM, etc.) and run the uvicorn command above. Example Render
start command: `uvicorn app:app --host 0.0.0.0 --port $PORT`. The page auto-refreshes
every 5 minutes and has a Reload button.

> The managed agent writes `/latest.json` + `/findings/<timestamp>.json` to the memory
> store on every run, so this dashboard is always current and independent of any
> desktop app being open.
