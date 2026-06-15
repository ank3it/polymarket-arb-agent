"""Orchestrator: fetch markets -> run detectors -> route -> paper ledger."""
from __future__ import annotations

import logging

from polymarket_arb_agent.config import Settings, get_settings
from polymarket_arb_agent.detectors import ALL_DETECTORS, Candidate
from polymarket_arb_agent.marketdata import MarketData
from polymarket_arb_agent.models import OrderTicket, Strategy
from polymarket_arb_agent.router import Router
from polymarket_arb_agent.store import Store

logger = logging.getLogger(__name__)


class ArbAgent:
    def __init__(self, settings: Settings | None = None) -> None:
        self.s = settings or get_settings()
        self.md = MarketData(self.s)

    async def scan(
        self, *, limit_events: int = 40, strategies: list[Strategy] | None = None,
        persist: bool = True,
    ) -> tuple[list[OrderTicket], int]:
        strategies = strategies or list(ALL_DETECTORS)
        events = await self.md.list_events(limit=limit_events)

        candidates: list[Candidate] = []
        for strat in strategies:
            try:
                found = await ALL_DETECTORS[strat](self.md, self.s, events)
                logger.info("%s: %d candidate(s)", strat.value, len(found))
                candidates.extend(found)
            except Exception as exc:  # noqa: BLE001
                logger.error("detector %s failed: %s", strat.value, exc)

        tickets = Router(self.s).route(candidates)

        if persist and tickets:
            store = Store(self.s.database_path)
            for t in tickets:
                store.record_paper_ticket(t)
            store.close()
        return tickets, len(candidates)
