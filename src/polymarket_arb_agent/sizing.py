"""Position sizing under per-market, per-strategy, and portfolio caps."""
from __future__ import annotations

from polymarket_arb_agent.config import Settings
from polymarket_arb_agent.models import Strategy


class SizingEngine:
    """Tracks running exposure and caps each opportunity's size. Pure until commit()."""

    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self._strategy_used: dict[Strategy, float] = {}
        self._portfolio_used: float = 0.0

    def remaining_caps_usd(self, strategy: Strategy) -> float:
        per_market = self.s.per_market_cap_usd
        per_strategy = self.s.per_strategy_cap_usd - self._strategy_used.get(strategy, 0.0)
        portfolio = self.s.portfolio_cap_usd - self._portfolio_used
        return max(0.0, min(per_market, per_strategy, portfolio))

    def cap_units(
        self, strategy: Strategy, cost_per_unit: float, max_units_liquidity: float
    ) -> float:
        """Largest units allowed by liquidity AND remaining caps."""
        if cost_per_unit <= 0:
            return 0.0
        cap_usd = self.remaining_caps_usd(strategy)
        max_units_by_cap = cap_usd / cost_per_unit
        return max(0.0, min(max_units_liquidity, max_units_by_cap))

    def commit(self, strategy: Strategy, capital_usd: float) -> None:
        self._strategy_used[strategy] = self._strategy_used.get(strategy, 0.0) + capital_usd
        self._portfolio_used += capital_usd

    @property
    def portfolio_used(self) -> float:
        return self._portfolio_used
