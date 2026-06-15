"""Tiny dashboard backend that reads arbitrage findings from a Claude memory store.

The Anthropic API key lives server-side (env var) and is never exposed to the
browser. The page fetches same-origin /api/findings and /api/history.

Run:
    pip install -r requirements.txt
    export ANTHROPIC_API_KEY=sk-ant-...      # key with managed-agents access
    export MEMSTORE_ID=memstore_...          # the arb findings store
    uvicorn app:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

API = "https://api.anthropic.com/v1"
KEY = os.environ.get("ANTHROPIC_API_KEY", "")
MEMSTORE_ID = os.environ.get("MEMSTORE_ID", "")
HEADERS = {
    "x-api-key": KEY,
    "anthropic-version": "2023-06-01",
    "anthropic-beta": "managed-agents-2026-04-01",
}

app = FastAPI(title="Polymarket Arb Dashboard")


async def _get(path: str, params: dict | None = None) -> dict:
    async with httpx.AsyncClient(timeout=20.0) as c:
        r = await c.get(f"{API}{path}", headers=HEADERS, params=params)
        r.raise_for_status()
        return r.json()


def _memories(listing: dict) -> list[dict]:
    return listing.get("data") or listing.get("memories") or []


@app.get("/api/findings")
async def findings() -> JSONResponse:
    """The most recent run (memory /latest.json)."""
    if not (KEY and MEMSTORE_ID):
        return JSONResponse({"error": "Set ANTHROPIC_API_KEY and MEMSTORE_ID"}, status_code=500)
    listing = await _get(f"/memory_stores/{MEMSTORE_ID}/memories", {"path_prefix": "/"})
    latest = next((m for m in _memories(listing) if m.get("path") == "/latest.json"), None)
    if not latest:
        return JSONResponse({"count": 0, "tickets": [], "updated_at": None})
    full = await _get(f"/memory_stores/{MEMSTORE_ID}/memories/{latest['id']}")
    try:
        return JSONResponse(json.loads(full.get("content", "{}")))
    except json.JSONDecodeError:
        return JSONResponse({"count": 0, "tickets": [], "error": "bad latest.json"})


@app.get("/api/history")
async def history() -> JSONResponse:
    """Per-run totals over time (from /findings/*.json) for the trend line."""
    if not (KEY and MEMSTORE_ID):
        return JSONResponse([], status_code=500)
    listing = await _get(f"/memory_stores/{MEMSTORE_ID}/memories", {"path_prefix": "/findings"})
    out = []
    for m in _memories(listing):
        try:
            full = await _get(f"/memory_stores/{MEMSTORE_ID}/memories/{m['id']}")
            d = json.loads(full.get("content", "{}"))
            out.append({"updated_at": d.get("updated_at"), "count": d.get("count"),
                        "total_capital": d.get("total_capital"),
                        "total_expected_profit": d.get("total_expected_profit")})
        except (httpx.HTTPError, json.JSONDecodeError):
            continue
    out.sort(key=lambda x: x.get("updated_at") or "")
    return JSONResponse(out)


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
