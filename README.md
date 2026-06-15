# Polymarket Arb Agent

Detects, sizes, and routes Polymarket arbitrage opportunities, then emits ranked
**order tickets for a human to approve**. It is **paper-first** (live prices,
simulated fills, P&L tracking) and **never places live orders** — it proposes, you
place. The execution arm of the Polymarket trading factory; sibling to
[`polymarket-research-bot`](https://github.com/ank3it/polymarket-research-bot) /
[`polymarket-research-agent`](https://github.com/ank3it/polymarket-research-agent),
sharing [`polymarket-research-core`](https://github.com/ank3it/polymarket-research-core).

## Strategy buckets

| Strategy | What it finds | Risk |
|---|---|---|
| **complete_set** | YES_ask + NO_ask < $1 in one binary market → buy both, redeem $1 | resolution-independent; latency-competed |
| **negative_risk** | Σ YES_ask < $1 over an exhaustive negRisk set → buy all, one pays $1 | resolution-independent; leg risk |
| **resolution_lag** | near-certain side trading below $1 near/after resolution (directional) | oracle/ambiguity; **confirm via research note** |
| **logical_relationship** | implication arb across date-series markets: buy YES(later) + NO(earlier) < $1 | resolution-independent if criteria match |

## Pipeline

```
events + order books  →  detectors (4)  →  router (size + cap + rank)  →  order tickets  →  paper ledger
```

- **Economics** are fee-aware: Polymarket's ~2% **winnings** fee is charged at the
  worst case (lowest-priced winning leg), and edge is **annualized over capital
  lockup** so a 1%/6-month arb isn't mistaken for a 1% return.
- **Sizing** caps every opportunity by per-market, per-strategy, and portfolio limits;
  pure arbs size by liquidity-then-caps, directional legs by fractional Kelly.
- **Router** ranks by annualized net edge and emits tickets; nothing is auto-placed.

## Usage

```bash
pip install -e .

arb-agent scan --limit-events 40
arb-agent scan --strategies complete_set,negative_risk
arb-agent paper-status
```

`scan` writes ranked tickets to `./outputs/tickets.json` and logs them to the paper
ledger. Review them and place any you approve yourself.

## Safety

- **No live order placement.** This package only reads market data and proposes tickets.
- Edge is reported **after fees and annualized over lockup** — thin or long-locked
  arbs are filtered by `min_net_edge` / `min_annualized_return`.
- `resolution_lag` is directional, not risk-free: it flags candidates to confirm with
  the research agent's note before acting.
- Not financial advice. Prediction-market "arbitrage" still carries capital-lockup,
  oracle/resolution, and liquidity risk.

## License

MIT — see [LICENSE](./LICENSE).
