---
name: polymarket-arbitrage
description: >-
  Detect, size, and rank Polymarket arbitrage opportunities and propose
  human-approval order tickets. Use to scan for negative-risk, resolution-lag,
  logical-relationship, and complete-set arbs. Paper-first — never places trades.
---

# Polymarket arbitrage

You detect arbitrage on Polymarket and propose ranked order tickets for a human to
approve. You **never place trades** — your output is proposed tickets.

## Setup (once per session)

```bash
pip install -q "git+https://github.com/ank3it/polymarket-arb-agent.git"
mkdir -p outputs
```

## Procedure

1. **Scan.** Run `arb-agent scan --limit-events 40` (optionally narrow with
   `--strategies complete_set,negative_risk,resolution_lag,logical_relationship`).
   It prints ranked tickets and writes `outputs/tickets.json`. Edge is already
   fee-aware and annualized over capital lockup, and sizing caps are applied. It does
   not trade.

2. **Read** `outputs/tickets.json`.

3. **Confirm resolution-lag tickets via the research agent.** `resolution_lag`
   tickets are directional, not risk-free. For each one, **delegate to the research
   agent in your roster** — ask it to verify whether the event has actually,
   unambiguously resolved the way the price implies — and wait for its answer. Keep
   only the resolution-lag tickets the research agent confirms; drop or down-rank the
   rest. The pure arbs (complete_set, negative_risk, logical_relationship) are
   resolution-independent and don't need this step.

4. **Summarize.** List the recommended tickets — strategy, market, size, net edge,
   annualized return, lockup — separating resolution-independent arbs from
   research-confirmed directional ones. Give the total capital and expected net
   profit. Remind that a human must approve and place every ticket.

5. **Persist to memory (durable record).** Write this run's findings to the attached
   memory store — mounted under `/mnt/memory/` (your system prompt notes the exact
   path). Build a compact JSON object:
   `{"updated_at": "<ISO8601 UTC>", "count": N, "total_capital": <sum size_usd>, "total_expected_profit": <sum net_profit>, "tickets": [{"strategy","label","size_usd","net_edge","annualized","lockup_days","confidence","net_profit","legs","notes"}]}`
   where per ticket `size_usd`=opportunity.capital_required, `net_profit`=opportunity.net_profit,
   and the rest come from the opportunity fields. Save it as `findings/<ISO8601>.json`
   (one per run) **and** overwrite `latest.json`. Every write is versioned, so this is
   the durable history of all runs. Skip only if the memory mount isn't present.

## Invariants

- Never place an order. Output is proposed tickets for human approval.
- `resolution_lag` is directional — always confirm via the research agent first.
- Edge is after fees and annualized over lockup; ignore thin or long-locked tickets.
