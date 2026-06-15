"""Strategy router: size candidates under caps, rank, emit order tickets.

NEVER places orders. Produces OrderTickets (status=proposed) for human approval.
"""
from __future__ import annotations

import logging
import uuid

from polymarket_arb_agent.config import Settings
from polymarket_arb_agent.detectors import Candidate
from polymarket_arb_agent.economics import ArbEconomics, annualize, arb_economics, kelly_units
from polymarket_arb_agent.models import Leg, Opportunity, OrderTicket, Side
from polymarket_arb_agent.sizing import SizingEngine

logger = logging.getLogger(__name__)


def _economics(candidate: Candidate, units: float, settings: Settings) -> ArbEconomics:
    prices = [l.price for l in candidate.legs]
    if candidate.kind == "arb":
        return arb_economics(prices, units, settings.winnings_fee, candidate.lockup_days)
    # directional (resolution-lag): expected-value economics at prob_est
    price = prices[0]
    p = candidate.prob_est or price
    capital = units * price
    exp_payout = units * p
    gross = exp_payout - capital
    fee = settings.winnings_fee * units * (1.0 - price) * p
    net = gross - fee
    net_edge = net / capital if capital > 0 else 0.0
    return ArbEconomics(units, capital, exp_payout, gross, fee, net, net_edge,
                        annualize(net_edge, candidate.lockup_days))


def _build_opportunity(c: Candidate, units: float, econ: ArbEconomics) -> Opportunity:
    legs = [Leg(market_id=l.market_id, token_id=l.token_id, outcome=l.outcome,
                side=Side.buy, price=l.price, size=units, label=l.label) for l in c.legs]
    return Opportunity(
        strategy=c.strategy, label=c.label, legs=legs,
        capital_required=econ.capital, guaranteed_payout=econ.payout,
        gross_profit=econ.gross_profit, net_profit=econ.net_profit, net_edge=econ.net_edge,
        lockup_days=c.lockup_days, annualized_return=econ.annualized_return,
        confidence=c.confidence, notes=c.notes,
    )


class Router:
    def __init__(self, settings: Settings) -> None:
        self.s = settings

    def route(self, candidates: list[Candidate]) -> list[OrderTicket]:
        # 1) per-unit economics (size-independent) for filtering + ranking
        enriched = []
        for c in candidates:
            if not c.legs:
                continue
            max_liq = min(l.max_shares for l in c.legs)
            econ = _economics(c, max(max_liq, 1e-9), self.s)
            if econ.net_edge < self.s.min_net_edge:
                continue
            if econ.annualized_return is not None and econ.annualized_return < self.s.min_annualized_return:
                continue
            enriched.append((c, max_liq, econ))

        # 2) rank by annualized return (None last), then net edge
        enriched.sort(key=lambda x: (x[2].annualized_return is not None,
                                     x[2].annualized_return or 0.0, x[2].net_edge), reverse=True)

        # 3) size under caps, emit tickets
        sizing = SizingEngine(self.s)
        tickets: list[OrderTicket] = []
        for c, max_liq, _ in enriched:
            cost_per_unit = sum(l.price for l in c.legs)
            if c.kind == "arb":
                units = sizing.cap_units(c.strategy, cost_per_unit, max_liq)
            else:
                price = c.legs[0].price
                remaining = sizing.remaining_caps_usd(c.strategy)
                kunits = kelly_units(c.prob_est or price, price, remaining, self.s.kelly_fraction)
                units = min(max_liq, kunits, remaining / price if price > 0 else 0.0)
            if units <= 0:
                continue
            econ = _economics(c, units, self.s)
            if econ.capital <= 0:
                continue
            opp = _build_opportunity(c, units, econ)
            sizing.commit(c.strategy, econ.capital)
            tickets.append(OrderTicket(
                id=f"tkt_{uuid.uuid4().hex[:10]}", strategy=c.strategy, label=c.label,
                opportunity=opp, size_usd=econ.capital, status="proposed",
            ))
        logger.info("Routed %d candidates -> %d tickets ($%.2f deployed)",
                    len(candidates), len(tickets), sizing.portfolio_used)
        return tickets
