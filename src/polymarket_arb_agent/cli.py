"""CLI for the arbitrage agent.

    arb-agent scan --limit-events 40
    arb-agent scan --strategies complete_set,negative_risk
    arb-agent paper-status

Paper-first + human-approved: scan proposes ranked order tickets and logs them to a
paper ledger. It NEVER places live orders.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
from pathlib import Path

from polymarket_arb_agent.config import get_settings
from polymarket_arb_agent.engine import ArbAgent
from polymarket_arb_agent.models import OrderTicket, Strategy
from polymarket_arb_agent.store import Store


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S",
    )


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:+.1f}%"


def _print_ticket(t: OrderTicket) -> None:
    o = t.opportunity
    ann = f"{o.annualized_return * 100:.0f}%/yr" if o.annualized_return is not None else "n/a"
    lock = f"{o.lockup_days:.0f}d" if o.lockup_days is not None else "?"
    print(f"\n  [{t.strategy.value}] {t.label}")
    print(f"    size ${o.capital_required:,.2f} → payout ${o.guaranteed_payout:,.2f} | "
          f"net edge {_pct(o.net_edge)} | annualized {ann} | lockup {lock} | conf {o.confidence:.0%}")
    for leg in o.legs:
        print(f"      • {leg.label}: {leg.side.value} {leg.size:,.0f} @ {leg.price:.3f}  (${leg.cost:,.2f})")
    print(f"    note: {o.notes}")


async def _scan(limit_events: int, strategies: list[Strategy] | None) -> int:
    tickets, n_cand = await ArbAgent().scan(limit_events=limit_events, strategies=strategies)
    print(f"\nScanned events → {n_cand} candidate(s) → {len(tickets)} proposed ticket(s)")
    print("=" * 60)
    deployed = sum(t.opportunity.capital_required for t in tickets)
    exp = sum(t.opportunity.net_profit for t in tickets)
    for t in tickets:
        _print_ticket(t)
    print("\n" + "=" * 60)
    print(f"Capital proposed: ${deployed:,.2f} | expected net profit: ${exp:,.2f}")

    # write artifacts
    out = Path("outputs"); out.mkdir(exist_ok=True)
    (out / "tickets.json").write_text(
        json.dumps([t.model_dump(mode="json") for t in tickets], indent=2), encoding="utf-8")
    print("Tickets written to ./outputs/tickets.json (logged to paper ledger).")
    print("Review and place approved tickets yourself — the agent does not trade.")
    return 0


def _paper_status() -> int:
    store = Store(get_settings().database_path)
    tot = store.totals()
    print("\nPaper ledger\n" + "=" * 40)
    print(f"  tickets:            {tot['tickets']}")
    print(f"  capital deployed:   ${tot['capital_deployed']:,.2f}")
    print(f"  expected net profit:${tot['expected_net_profit']:,.2f}")
    print(f"  blended net edge:   {tot['blended_net_edge'] * 100:.2f}%")
    print("\n  by strategy:")
    for r in store.by_strategy():
        print(f"    {r['strategy']:<22} {r['n']:>3} tickets  ${r['cap']:>10,.2f}  "
              f"profit ${r['profit']:>9,.2f}")
    store.close()
    return 0


def main() -> None:
    p = argparse.ArgumentParser(prog="arb-agent", description=__doc__)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="command", required=True)
    ps = sub.add_parser("scan", help="detect, size, and propose tickets")
    ps.add_argument("--limit-events", type=int, default=40)
    ps.add_argument("--strategies", default=None,
                    help="comma list: complete_set,negative_risk,resolution_lag,logical_relationship")
    sub.add_parser("paper-status", help="show the paper ledger")

    args = p.parse_args()
    _setup_logging(args.verbose)
    _ = get_settings()

    if args.command == "scan":
        strategies = None
        if args.strategies:
            strategies = [Strategy(s.strip()) for s in args.strategies.split(",") if s.strip()]
        rc = asyncio.run(_scan(args.limit_events, strategies))
    elif args.command == "paper-status":
        rc = _paper_status()
    else:  # pragma: no cover
        p.error("unknown command")
        rc = 2
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
