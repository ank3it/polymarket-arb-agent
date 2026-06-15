"""Arbitrage economics: fee-aware net edge, lockup annualization, Kelly sizing.

Fee model: Polymarket charges ~2% on WINNINGS. For a basket where exactly one leg
pays $1/unit, the winning leg's winnings are (1 - its price). We charge the
WORST case (the lowest-priced leg, i.e. the largest winnings) so reported net edge
is conservative.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ArbEconomics:
    units: float
    capital: float          # USD deployed (sum of buy costs)
    payout: float           # USD returned at resolution (units * $1)
    gross_profit: float     # payout - capital
    fee: float              # worst-case winnings fee
    net_profit: float
    net_edge: float         # net_profit / capital
    annualized_return: float | None


def annualize(net_edge: float, lockup_days: float | None) -> float | None:
    """Simple (non-compounded) annualization over the capital-lockup window."""
    if lockup_days is None or lockup_days <= 0:
        return None
    return net_edge * 365.0 / lockup_days


def arb_economics(
    leg_prices: list[float],
    units: float,
    winnings_fee: float,
    lockup_days: float | None = None,
) -> ArbEconomics:
    """Economics for a basket of mutually-exclusive buy legs, each of `units` shares,
    where exactly one pays $1/unit at resolution.

    Works for complete-set (prices = [p_yes, p_no]) and negative-risk
    (prices = [p_1, ..., p_n]).
    """
    sum_p = sum(leg_prices)
    capital = units * sum_p
    payout = units * 1.0
    gross = payout - capital
    # worst-case winning leg = lowest purchase price (largest winnings)
    worst_winnings = units * (1.0 - min(leg_prices)) if leg_prices else 0.0
    fee = winnings_fee * max(0.0, worst_winnings)
    net = gross - fee
    net_edge = net / capital if capital > 0 else 0.0
    return ArbEconomics(
        units=units, capital=capital, payout=payout, gross_profit=gross,
        fee=fee, net_profit=net, net_edge=net_edge,
        annualized_return=annualize(net_edge, lockup_days),
    )


def kelly_units(
    prob: float, price: float, bankroll_usd: float, kelly_fraction: float
) -> float:
    """Fractional-Kelly position size (in shares) for a single binary buy at `price`
    with estimated win prob `prob`. Used for resolution-dependent legs, not pure arb.

    Binary payoff: stake `price` to win `(1-price)`. Kelly f* = (b*p - q)/b with
    b = (1-price)/price, q = 1-p.
    """
    if not (0 < price < 1) or prob <= price:
        return 0.0
    b = (1.0 - price) / price
    edge = (b * prob - (1.0 - prob)) / b   # = prob - price/... -> fraction of bankroll
    f = max(0.0, edge) * kelly_fraction
    stake_usd = f * bankroll_usd
    return stake_usd / price                # shares
