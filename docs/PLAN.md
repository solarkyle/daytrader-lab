# Daytrader Lab - Master Plan (v1, 2026-07-12)

Goal: active day-trading bots, iterated until profitable - with backtests honest
enough that "profitable" means live-plausible, not curve-fit. Research base:
`research/01_papers.md`, `02_llm_agents.md`, `03_ross_cameron.md`,
`04_infra_data.md`.

## Research verdict in one paragraph

The literature's one replicated retail-scale day-trading result is: trade only
"stocks in play" (RVOL >= 2-5x, news/gap-driven), opening-range/pullback
structures, vol-sized, EOD flat (Zarattini ORB Sharpe ~2.8 claimed, shrinks
under replication but stays interesting). On the Ross Cameron universe
specifically, the STRUCTURAL statistical edge is the SHORT side: 60-75% of big
small-cap gappers close below open, ~84.5% of premarket gains retrace by open,
and the one published after-cost-positive backtest is the day-1 gap fade
(n=3,636). His long playbook is codeable but the honest prior is ~zero after
costs (his own results ride top-percentile execution + audience reflexivity;
FTC found the vast majority of his students lost money). LLM agents that
DECIDE trades are refuted (leakage-inflated; live arenas show fee bleed);
LLMs as EXTRACTORS (catalyst classification, dilution risk from filings) are
real and cheap. Everything dies to costs unless the rule itself is cost-aware.

## Strategy candidates (ranked by evidence x feasibility)

| # | Strategy | Side | Evidence prior | Data needs |
|---|---|---|---|---|
| C1 | Day-1 gap fade (S2: OPB / PMH-rejection / post-parabolic) | SHORT | Strongest (structural fade stats + published after-cost backtest) | 1-min incl. premarket, delisted, float, borrow model |
| C2 | ORB on Stocks-in-Play (RVOL>=2 + catalyst filter, 5-min range, ATR stop, EOD flat) | BOTH | Strong-ish (Zarattini + replications) | same minus borrow |
| C3 | Kalshi spike-fade productionization | BOTH | Local: passed a prior paper gate; local tick capture | pulse.db tick capture |
| C4 | Long gap-and-go / micro-pullback (Cameron core, S1) | LONG | Weak prior - tested honestly anyway, expected to fail gates | same as C1 |
| C5 | Halt-resumption continuation (S3) | LONG | Underpowered; overlay only | same + halt feed |
| C6 | LLM catalyst classifier + dilution analyzer (features for C1/C2/C4) | n/a | Solid as EXTRACTOR | Alpaca news (free, 2015+), EDGAR |

## Kill gates (pre-registered)

- **Gate H (harness integrity)** - before any strategy result counts:
  lookahead shift-audit passes; fill simulator refuses fills > participation
  caps; halt sim verified against known halt days; SSR state machine unit
  tests; synthetic-tape tests (a strategy with no edge must show ~zero net
  P&L minus costs on random-walk tapes).
- **Gate B (backtest)** per strategy: net-of-pessimistic-costs (entry
  half-spread + 0.5-1% adverse slippage, 2% stop slippage, participation
  <=1% PM vol / <=5% bar vol, locate fees for shorts, halt gap-through):
  Sharpe >= 1.0, t >= 2, >= 100 trades, positive in >= 3 of 4 regime splits,
  top-5-day P&L concentration < 50%, parameter jitter +/-20% doesn't kill it.
- **Gate O (held-out)**: final 12 months untouched until a strategy passes
  Gate B; held-out result is THE result. MISS = kill or redesign, no re-runs.
- **Gate P (paper)**: >= 1 month live paper; intended-vs-filled within modeled
  slippage; paper P&L within 1 sigma of backtest expectation.
- Live money only after P, small, and only by explicit manual human decision.
  Nothing in this repo executes trades.

## Phases

1. **DONE** - research fan-out (4 reports in research/).
2. **DONE** - build harness (engine/) + C3 Kalshi backtest (kalshi/) in
   parallel; both fully local, no purchases needed. C3 result: refuted, see
   `kalshi/REPORT.md`.
3. **BLOCKED ON DATA** - equity data: recommended Massive (ex-Polygon)
   Starter $29/mo (5yr 1-min flat files, delisted included, premarket) -
   requires signup/payment. $0 fallback: Alpaca account (free SIP minute
   bars 2016+, but survivorship-risky for delisted gappers) - requires an
   account + keys. Also free/no-key: SEC companyfacts floats, Nasdaq halt/SSR
   archives (start archiving daily NOW - only ~1yr retained).
4. Universe builder (gappers.parquet per day) + C1/C2/C4 implementations ->
   Gate B -> iterate (parameter variants judged ONLY by the harness).
5. Gate O -> Gate P (Alpaca paper trading with intended-vs-filled logging).
6. C6 LLM extractors as features once base strategies are gated.
