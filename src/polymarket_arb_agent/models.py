"""Data contracts for the arbitrage agent."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Strategy(str, Enum):
    complete_set = "complete_set"            # YES + NO < $1 in one binary market
    negative_risk = "negative_risk"          # sum of YES < $1 over an exhaustive set
    resolution_lag = "resolution_lag"        # near-certain side below $1 pre-resolution
    logical_relationship = "logical_relationship"  # monotonicity / implication violation


class Side(str, Enum):
    buy = "buy"
    sell = "sell"


class BookLevel(BaseModel):
    price: float
    size: float  # shares available at this price

    @property
    def usd(self) -> float:
        return self.price * self.size


class OrderBook(BaseModel):
    token_id: str
    bids: list[BookLevel] = Field(default_factory=list)  # buyers
    asks: list[BookLevel] = Field(default_factory=list)   # sellers

    def best_ask(self) -> BookLevel | None:
        return min(self.asks, key=lambda x: x.price) if self.asks else None

    def best_bid(self) -> BookLevel | None:
        return max(self.bids, key=lambda x: x.price) if self.bids else None

    def shares_available_to_buy(self, max_price: float) -> tuple[float, float]:
        """(shares, usd_cost) buyable at or below max_price across ask levels."""
        shares = cost = 0.0
        for lvl in sorted(self.asks, key=lambda x: x.price):
            if lvl.price > max_price + 1e-9:
                break
            shares += lvl.size
            cost += lvl.usd
        return shares, cost


class Leg(BaseModel):
    market_id: str
    token_id: str
    outcome: str           # e.g. "Yes" / "No" / candidate name
    side: Side
    price: float           # execution price per share
    size: float            # shares
    label: str = ""

    @property
    def cost(self) -> float:
        return self.price * self.size


class Opportunity(BaseModel):
    strategy: Strategy
    label: str                          # event/market title
    legs: list[Leg] = Field(default_factory=list)

    capital_required: float = 0.0       # sum of buy-leg costs at chosen size
    guaranteed_payout: float = 0.0      # payout at resolution (units * $1 for arbs)
    gross_profit: float = 0.0           # payout - capital (pre-fee)
    net_profit: float = 0.0             # after winnings fee
    net_edge: float = 0.0               # net_profit / capital_required
    lockup_days: float | None = None
    annualized_return: float | None = None  # net_edge annualized over lockup
    confidence: float = 1.0             # 1.0 = resolution-independent arb; <1 otherwise
    notes: str = ""
    detected_at: datetime = Field(default_factory=_now)


class OrderTicket(BaseModel):
    id: str
    strategy: Strategy
    label: str
    opportunity: Opportunity
    size_usd: float
    status: str = "proposed"            # proposed -> approved/placed/rejected (manual)
    created_at: datetime = Field(default_factory=_now)


class PaperFill(BaseModel):
    ticket_id: str
    leg_label: str
    token_id: str
    side: Side
    price: float
    size: float
    filled_at: datetime = Field(default_factory=_now)
