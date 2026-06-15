"""Configuration: Polymarket endpoints, fee model, sizing caps, thresholds."""
from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Polymarket public read endpoints (no auth)
    gamma_url: str = "https://gamma-api.polymarket.com"
    clob_url: str = "https://clob.polymarket.com"

    # Fee model — Polymarket charges ~2% on WINNINGS (not on stake).
    winnings_fee: float = 0.02

    # Opportunity thresholds
    min_net_edge: float = 0.005          # 0.5% locked profit after fees, min to report
    min_annualized_return: float = 0.10  # 10%/yr hurdle after annualizing over lockup
    min_leg_liquidity_usd: float = 20.0  # ignore legs thinner than this at top of book

    # Sizing caps (USD)
    per_market_cap_usd: float = 250.0
    per_strategy_cap_usd: float = 1000.0
    portfolio_cap_usd: float = 5000.0

    # Fractional Kelly for resolution-dependent / value legs (not pure arb)
    kelly_fraction: float = 0.25

    # Resolution-lag detector heuristics
    reslag_min_price: float = 0.90       # near-certain side trades at/above this
    reslag_max_price: float = 0.99       # but below this (room to $1)
    reslag_max_days: float = 7.0         # within N days of resolution (or past end)
    reslag_assumed_prob: float = 0.97    # heuristic resolve prob (confirm via research)

    # Detector scan bounds (keep order-book fetches reasonable)
    scan_market_limit: int = 60          # max binary markets scanned for complete-set
    max_negrisk_legs: int = 80           # skip neg-risk events larger than this

    # Storage
    database_path: str = "arb_agent.db"


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
