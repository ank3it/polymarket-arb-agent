"""Strategy detectors. Each returns Candidates (unsized); the router sizes them.

Buckets:
  - complete_set         : YES_ask + NO_ask < $1 in one binary market
  - negative_risk        : sum of YES_ask < $1 over an exhaustive (negRisk) event
  - resolution_lag       : near-certain side below $1 near/after resolution (directional)
  - logical_relationship : implication arb across date-series markets in an event
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from polymarket_arb_agent.config import Settings
from polymarket_arb_agent.marketdata import Event, MarketData, MarketLeg
from polymarket_arb_agent.models import Strategy

logger = logging.getLogger(__name__)


@dataclass
class LegSpec:
    market_id: str
    token_id: str
    outcome: str
    price: float          # best-ask price to BUY at
    max_shares: float     # depth available at that price
    label: str = ""


@dataclass
class Candidate:
    strategy: Strategy
    label: str
    legs: list[LegSpec] = field(default_factory=list)  # all buys
    lockup_days: float | None = None
    confidence: float = 1.0
    notes: str = ""
    kind: str = "arb"                 # "arb" | "directional"
    prob_est: float | None = None     # directional only


def _days_to(end: datetime | None) -> float | None:
    if not end:
        return None
    e = end if end.tzinfo else end.replace(tzinfo=timezone.utc)
    return (e - datetime.now(timezone.utc)).total_seconds() / 86400


# ---------------- complete-set ----------------
async def detect_complete_set(md: MarketData, settings: Settings, events: list[Event]) -> list[Candidate]:
    legs: list[MarketLeg] = []
    for ev in events:
        legs.extend(ev.markets)
        if len(legs) >= settings.scan_market_limit:
            break
    legs = legs[: settings.scan_market_limit]

    tokens = [t for m in legs for t in (m.yes_token_id, m.no_token_id) if t]
    books = await md.get_books(tokens)

    out: list[Candidate] = []
    for m in legs:
        yb = books.get(m.yes_token_id or "")
        nb = books.get(m.no_token_id or "")
        if not yb or not nb:
            continue
        ya, na = yb.best_ask(), nb.best_ask()
        if not ya or not na:
            continue
        if ya.price + na.price >= 1.0:
            continue
        max_shares = min(ya.size, na.size)
        if max_shares * (ya.price + na.price) < settings.min_leg_liquidity_usd:
            continue
        out.append(Candidate(
            strategy=Strategy.complete_set, label=m.question[:90],
            lockup_days=_days_to(m.end_date), confidence=1.0,
            notes=f"YES ask {ya.price:.3f} + NO ask {na.price:.3f} = {ya.price+na.price:.3f} < 1",
            legs=[
                LegSpec(m.market_id, m.yes_token_id, "Yes", ya.price, ya.size, "buy YES"),
                LegSpec(m.market_id, m.no_token_id, "No", na.price, na.size, "buy NO"),
            ],
        ))
    return out


# ---------------- negative-risk ----------------
async def detect_negative_risk(md: MarketData, settings: Settings, events: list[Event]) -> list[Candidate]:
    out: list[Candidate] = []
    for ev in events:
        if not ev.neg_risk or not (1 < len(ev.markets) <= settings.max_negrisk_legs):
            continue
        yes_tokens = [m.yes_token_id for m in ev.markets if m.yes_token_id]
        books = await md.get_books(yes_tokens)
        legs: list[LegSpec] = []
        ok = True
        for m in ev.markets:
            b = books.get(m.yes_token_id or "")
            ask = b.best_ask() if b else None
            if not ask:
                ok = False
                break
            legs.append(LegSpec(m.market_id, m.yes_token_id, "Yes", ask.price, ask.size,
                                f"buy YES · {m.question[:32]}"))
        if not ok or not legs:
            continue
        total = sum(l.price for l in legs)
        if total >= 1.0:
            continue
        out.append(Candidate(
            strategy=Strategy.negative_risk, label=ev.title[:90],
            lockup_days=_days_to(ev.end_date), confidence=1.0,
            notes=f"{len(legs)} outcomes · sum(YES ask) = {total:.3f} < 1 (exhaustive negRisk set)",
            legs=legs,
        ))
    return out


# ---------------- resolution-lag (directional) ----------------
async def detect_resolution_lag(md: MarketData, settings: Settings, events: list[Event]) -> list[Candidate]:
    out: list[Candidate] = []
    scanned = 0
    for ev in events:
        for m in ev.markets:
            if scanned >= settings.scan_market_limit:
                break
            dtr = _days_to(m.end_date)
            near_expiry = dtr is None or dtr <= settings.reslag_max_days
            if not near_expiry:
                continue
            # which side is near-certain by Gamma price?
            side, tok = None, None
            if m.yes_price and settings.reslag_min_price <= m.yes_price <= settings.reslag_max_price:
                side, tok = "Yes", m.yes_token_id
            elif m.no_price and settings.reslag_min_price <= m.no_price <= settings.reslag_max_price:
                side, tok = "No", m.no_token_id
            if not side or not tok:
                continue
            scanned += 1
            book = await md.get_book(tok)
            ask = book.best_ask()
            if not ask or ask.price >= 0.99:
                continue
            out.append(Candidate(
                strategy=Strategy.resolution_lag, label=m.question[:90],
                lockup_days=dtr, confidence=0.7, kind="directional",
                prob_est=max(ask.price, settings.reslag_assumed_prob),
                notes=f"{side} near-certain at ask {ask.price:.3f}, "
                      f"{'past end' if dtr is None or dtr < 0 else f'{dtr:.1f}d to resolve'} "
                      f"— CONFIRM outcome via research note before placing",
                legs=[LegSpec(m.market_id, tok, side, ask.price, ask.size, f"buy {side}")],
            ))
        if scanned >= settings.scan_market_limit:
            break
    return out


# ---------------- logical-relationship (date-series implication) ----------------
_MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"], start=1)}


def _deadline_key(question: str) -> tuple[int, int] | None:
    """Extract a coarse (year, month) deadline from a question, if present."""
    q = question.lower()
    iso = re.search(r"(20\d{2})-(\d{2})-\d{2}", q)
    if iso:
        return int(iso.group(1)), int(iso.group(2))
    my = re.search(r"\b(" + "|".join(_MONTHS) + r")\s+(20\d{2})\b", q)
    if my:
        return int(my.group(2)), _MONTHS[my.group(1)]
    yr = re.search(r"\b(20\d{2})\b", q)
    if yr:
        return int(yr.group(1)), 13  # year-only sorts after any month of that year
    return None


async def detect_logical_relationship(md: MarketData, settings: Settings, events: list[Event]) -> list[Candidate]:
    out: list[Candidate] = []
    for ev in events:
        dated = [(m, k) for m in ev.markets if (k := _deadline_key(m.question)) is not None]
        if len(dated) < 2:
            continue
        dated.sort(key=lambda x: x[1])
        # implication: earlier-deadline YES  ⊆  later-deadline YES
        # arb combo: buy YES(later) + buy NO(earlier); min payout $1 if cost < $1
        tokens = [m.yes_token_id for m, _ in dated] + [m.no_token_id for m, _ in dated]
        books = await md.get_books([t for t in tokens if t])
        for i in range(len(dated) - 1):
            earlier, _ = dated[i]
            later, _ = dated[i + 1]
            yb = books.get(later.yes_token_id or "")
            nb = books.get(earlier.no_token_id or "")
            ya = yb.best_ask() if yb else None
            na = nb.best_ask() if nb else None
            if not ya or not na or ya.price + na.price >= 1.0:
                continue
            max_shares = min(ya.size, na.size)
            if max_shares * (ya.price + na.price) < settings.min_leg_liquidity_usd:
                continue
            out.append(Candidate(
                strategy=Strategy.logical_relationship, label=ev.title[:90],
                lockup_days=_days_to(later.end_date), confidence=0.9,
                notes=f"implication: '{earlier.question[:40]}' ⊆ '{later.question[:40]}' · "
                      f"YES(later) {ya.price:.3f} + NO(earlier) {na.price:.3f} < 1",
                legs=[
                    LegSpec(later.market_id, later.yes_token_id, "Yes", ya.price, ya.size, "buy YES(later)"),
                    LegSpec(earlier.market_id, earlier.no_token_id, "No", na.price, na.size, "buy NO(earlier)"),
                ],
            ))
    return out


ALL_DETECTORS = {
    Strategy.complete_set: detect_complete_set,
    Strategy.negative_risk: detect_negative_risk,
    Strategy.resolution_lag: detect_resolution_lag,
    Strategy.logical_relationship: detect_logical_relationship,
}
