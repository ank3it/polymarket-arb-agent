"""SQLite paper-trade ledger. Records proposed tickets and simulated fills."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from polymarket_arb_agent.models import OrderTicket, Side

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id TEXT PRIMARY KEY,
    strategy TEXT, label TEXT, status TEXT,
    size_usd REAL, net_profit REAL, net_edge REAL, annualized REAL,
    created_at TEXT, json TEXT
);
CREATE TABLE IF NOT EXISTS paper_fills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id TEXT, leg_label TEXT, token_id TEXT, side TEXT,
    price REAL, size REAL, filled_at TEXT
);
"""


class Store:
    def __init__(self, path: str) -> None:
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(_SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def record_paper_ticket(self, t: OrderTicket) -> None:
        """Save a proposed ticket and simulate fills at the quoted leg prices."""
        self.conn.execute(
            "INSERT OR REPLACE INTO tickets(id,strategy,label,status,size_usd,net_profit,"
            "net_edge,annualized,created_at,json) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (t.id, t.strategy.value, t.label, "paper", t.size_usd,
             t.opportunity.net_profit, t.opportunity.net_edge,
             t.opportunity.annualized_return, t.created_at.isoformat(),
             t.model_dump_json()),
        )
        now = datetime.now(timezone.utc).isoformat()
        for leg in t.opportunity.legs:
            self.conn.execute(
                "INSERT INTO paper_fills(ticket_id,leg_label,token_id,side,price,size,filled_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (t.id, leg.label, leg.token_id, Side.buy.value, leg.price, leg.size, now),
            )
        self.conn.commit()

    def totals(self) -> dict[str, float]:
        row = self.conn.execute(
            "SELECT COUNT(*) n, COALESCE(SUM(size_usd),0) cap, "
            "COALESCE(SUM(net_profit),0) profit FROM tickets WHERE status='paper'"
        ).fetchone()
        cap = float(row["cap"] or 0.0)
        profit = float(row["profit"] or 0.0)
        return {"tickets": int(row["n"]), "capital_deployed": cap,
                "expected_net_profit": profit,
                "blended_net_edge": (profit / cap) if cap > 0 else 0.0}

    def by_strategy(self) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT strategy, COUNT(*) n, COALESCE(SUM(size_usd),0) cap, "
            "COALESCE(SUM(net_profit),0) profit FROM tickets WHERE status='paper' "
            "GROUP BY strategy ORDER BY profit DESC"
        ).fetchall()
