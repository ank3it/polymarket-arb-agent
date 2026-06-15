"""Unit tests for arb math, sizing, routing, parsing (no network)."""
from __future__ import annotations

from polymarket_arb_agent.config import Settings
from polymarket_arb_agent.detectors import Candidate, LegSpec, _deadline_key
from polymarket_arb_agent.economics import annualize, arb_economics, kelly_units
from polymarket_arb_agent.models import BookLevel, OrderBook, Strategy
from polymarket_arb_agent.router import Router
from polymarket_arb_agent.sizing import SizingEngine


def _settings(**kw) -> Settings:
    base = dict(_env_file=None, per_market_cap_usd=100.0, per_strategy_cap_usd=1000.0,
                portfolio_cap_usd=5000.0, min_net_edge=0.005, min_annualized_return=0.0,
                winnings_fee=0.02)
    base.update(kw)
    return Settings(**base)


# ---- order book ----
def test_orderbook_best():
    ob = OrderBook(token_id="t",
                   bids=[BookLevel(price=0.40, size=10), BookLevel(price=0.42, size=5)],
                   asks=[BookLevel(price=0.50, size=8), BookLevel(price=0.48, size=3)])
    assert ob.best_bid().price == 0.42
    assert ob.best_ask().price == 0.48
    shares, cost = ob.shares_available_to_buy(0.50)
    assert shares == 11  # 3 @0.48 + 8 @0.50
    assert round(cost, 2) == round(3 * 0.48 + 8 * 0.50, 2)


# ---- economics ----
def test_arb_economics_complete_set():
    e = arb_economics([0.48, 0.49], units=100, winnings_fee=0.02, lockup_days=30)
    assert e.capital == 97.0
    assert e.payout == 100.0
    assert round(e.gross_profit, 4) == 3.0
    # worst-case winnings = 100*(1-0.48)=52 ; fee=1.04 ; net=1.96
    assert round(e.fee, 4) == 1.04
    assert round(e.net_profit, 4) == 1.96
    assert round(e.net_edge, 4) == round(1.96 / 97.0, 4)
    assert e.annualized_return > e.net_edge  # 30d lockup annualizes up


def test_arb_economics_negative_risk_three_way():
    e = arb_economics([0.30, 0.30, 0.30], units=50, winnings_fee=0.02)
    assert round(e.capital, 2) == 45.0
    assert e.payout == 50.0
    assert e.net_profit < e.gross_profit  # fee applied
    assert e.annualized_return is None     # no lockup given


def test_annualize():
    assert round(annualize(0.02, 30), 4) == round(0.02 * 365 / 30, 4)
    assert annualize(0.02, None) is None


def test_kelly_units():
    # prob 0.6, price 0.5, bankroll 1000, quarter Kelly -> 100 shares
    assert round(kelly_units(0.60, 0.50, 1000, 0.25), 2) == 100.0
    assert kelly_units(0.40, 0.50, 1000, 0.25) == 0.0  # no edge


# ---- sizing ----
def test_sizing_caps():
    s = _settings()
    eng = SizingEngine(s)
    units = eng.cap_units(Strategy.complete_set, cost_per_unit=0.97, max_units_liquidity=1000)
    assert round(units * 0.97, 2) == 100.0  # capped by per_market_cap_usd
    eng.commit(Strategy.complete_set, 100.0)
    assert eng.portfolio_used == 100.0


# ---- deadline parser ----
def test_deadline_key():
    assert _deadline_key("Will X happen by June 2026?") == (2026, 6)
    assert _deadline_key("Resolves 2026-09-01") == (2026, 9)
    assert _deadline_key("Something in 2027") == (2027, 13)
    assert _deadline_key("no date here") is None


# ---- router ----
def _arb_candidate(strategy, p1, p2, shares=1000, lockup=30, label="x"):
    return Candidate(
        strategy=strategy, label=label, lockup_days=lockup, confidence=1.0,
        legs=[LegSpec("m1", "tA", "Yes", p1, shares, "buy YES"),
              LegSpec("m1", "tB", "No", p2, shares, "buy NO")],
    )


def test_router_sizes_and_caps():
    s = _settings(per_market_cap_usd=100.0)
    cands = [_arb_candidate(Strategy.complete_set, 0.48, 0.49)]
    tickets = Router(s).route(cands)
    assert len(tickets) == 1
    t = tickets[0]
    assert t.strategy == Strategy.complete_set
    assert round(t.opportunity.capital_required, 2) == 100.0  # per-market capped
    assert t.opportunity.net_profit > 0
    assert t.status == "proposed"


def test_router_filters_non_arb():
    # YES+NO sum >= 1 would never be produced as an arb candidate, but a thin/negative
    # edge candidate (sum 0.999) should be filtered by min_net_edge.
    s = _settings(min_net_edge=0.01)
    cands = [_arb_candidate(Strategy.complete_set, 0.50, 0.499)]
    tickets = Router(s).route(cands)
    assert tickets == []


def test_router_portfolio_cap_across_strategies():
    s = _settings(per_market_cap_usd=100.0, per_strategy_cap_usd=100.0, portfolio_cap_usd=150.0)
    cands = [
        _arb_candidate(Strategy.complete_set, 0.40, 0.40, label="a"),
        _arb_candidate(Strategy.negative_risk, 0.40, 0.40, label="b"),
    ]
    tickets = Router(s).route(cands)
    total = sum(t.opportunity.capital_required for t in tickets)
    assert total <= 150.0 + 1e-6  # portfolio cap respected
