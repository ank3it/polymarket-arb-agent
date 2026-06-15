"""Polymarket market data for arbitrage: order books + multi-outcome events.

Public read endpoints, no auth. Builds on polymarket-research-core's conventions.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any

import httpx
from pydantic import BaseModel, Field

from polymarket_arb_agent.config import Settings, get_settings
from polymarket_arb_agent.models import BookLevel, OrderBook

logger = logging.getLogger(__name__)


def _loads_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value:
        try:
            p = json.loads(value)
            return p if isinstance(p, list) else []
        except json.JSONDecodeError:
            return []
    return []


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


class MarketLeg(BaseModel):
    """A binary YES/NO market within an event."""

    market_id: str
    question: str
    yes_token_id: str | None = None
    no_token_id: str | None = None
    yes_price: float | None = None   # Gamma's last/implied YES price
    no_price: float | None = None
    end_date: datetime | None = None


class Event(BaseModel):
    id: str
    title: str
    neg_risk: bool = False
    end_date: datetime | None = None
    markets: list[MarketLeg] = Field(default_factory=list)


def _parse_market_leg(m: dict[str, Any]) -> MarketLeg | None:
    outcomes = [str(o) for o in _loads_list(m.get("outcomes"))]
    prices = [float(p) for p in _loads_list(m.get("outcomePrices"))]
    tokens = [str(t) for t in _loads_list(m.get("clobTokenIds"))]
    if len(outcomes) != 2:  # binary only
        return None
    idx = {o: i for i, o in enumerate(outcomes)}
    yi, ni = idx.get("Yes"), idx.get("No")
    return MarketLeg(
        market_id=str(m.get("id") or m.get("conditionId") or m.get("slug")),
        question=str(m.get("question", "")),
        yes_token_id=tokens[yi] if yi is not None and yi < len(tokens) else None,
        no_token_id=tokens[ni] if ni is not None and ni < len(tokens) else None,
        yes_price=prices[yi] if yi is not None and yi < len(prices) else None,
        no_price=prices[ni] if ni is not None and ni < len(prices) else None,
        end_date=_parse_dt(m.get("endDate")),
    )


class MarketData:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def list_events(
        self, *, limit: int = 40, neg_risk_only: bool = False, order: str = "volume"
    ) -> list[Event]:
        params = {"limit": limit, "closed": "false", "active": "true",
                  "order": order, "ascending": "false"}
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.get(f"{self.settings.gamma_url}/events", params=params)
            resp.raise_for_status()
            data = resp.json()
        rows = data if isinstance(data, list) else data.get("data", [])

        events: list[Event] = []
        for e in rows:
            neg = bool(e.get("negRisk") or e.get("enableNegRisk"))
            if neg_risk_only and not neg:
                continue
            legs = [leg for m in e.get("markets", []) if (leg := _parse_market_leg(m))]
            if not legs:
                continue
            events.append(Event(
                id=str(e.get("id") or e.get("slug")),
                title=str(e.get("title", "")),
                neg_risk=neg,
                end_date=_parse_dt(e.get("endDate")),
                markets=legs,
            ))
        logger.info("Fetched %d events (neg_risk_only=%s)", len(events), neg_risk_only)
        return events

    async def get_book(self, token_id: str) -> OrderBook:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(f"{self.settings.clob_url}/book",
                                    params={"token_id": token_id})
            if resp.status_code != 200:
                return OrderBook(token_id=token_id)
            d = resp.json()

        def levels(side: str) -> list[BookLevel]:
            out = []
            for lv in d.get(side, []) or []:
                try:
                    out.append(BookLevel(price=float(lv["price"]), size=float(lv["size"])))
                except (KeyError, TypeError, ValueError):
                    continue
            return out

        return OrderBook(token_id=token_id, bids=levels("bids"), asks=levels("asks"))

    async def get_books(self, token_ids: list[str]) -> dict[str, OrderBook]:
        """Fetch many books concurrently (bounded)."""
        sem = asyncio.Semaphore(8)

        async def one(tid: str) -> tuple[str, OrderBook]:
            async with sem:
                return tid, await self.get_book(tid)

        results = await asyncio.gather(*(one(t) for t in token_ids if t))
        return dict(results)
