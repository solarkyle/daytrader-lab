# Spike-Fade Backtest on Kalshi Pulse Tick Data — Report

Date: 2026-07-12
Data: a local `pulse.db` tick capture from the kalshi-system poller (opened read-only)
Code: `backtest_spikefade.py`, `fees.py`, `audit_data.py` (this directory)
Raw outputs: `results.json`, `trades_out.json`, `audit_results.json`

## Verdict (up front)

**No edge. Spike-fade is decisively money-losing on this data, before and after fees, in-sample and held-out, in every one of the 12 pre-declared parameter combos.**

- Held-out (last 40% of session): selected combo net **-$65.64** on **33 trades**, per-trade t-stat **-7.99**, win rate **3%**, hourly Sharpe **-2.0**.
- It is not just cost drag: **gross P&L is also negative** (-$37.23 gross, -$28.41 fees). The fade direction itself loses.
- It **fails the randomized-entry control**: strategy net (-$65.64) landed at the **1st percentile** of 200 random-entry runs with identical costs and exits (control mean -$41.35, p5 -$54.06). Random direction beats fading — i.e., on this data, 5-15c intraday spikes **continue** rather than revert. If anything, the tradable signal here is spike-*continuation*, not fade (not tested further; out of scope).
- This contradicts the prior session's "spike-fade passing gate in paper trading" — that result is not reproducible as a quoted-price, fee-inclusive backtest on this dataset.
- **The biggest caveat is the data itself: one ~11-hour session.** See audit. This backtest can *refute* the edge on this sample; it cannot establish anything about other days.

---

## 1. Data audit (decides what's testable)

| Item | Value |
|---|---|
| market_snapshots | 1,573,071 rows, 3,491 tickers |
| trades | 1,139,649 rows, 82,271 tickers |
| Time span | 2026-04-24 23:44 UTC -> 2026-04-25 16:40 UTC (**0.71 days total**) |
| Continuous coverage | ~2 min stub on Apr 24, then a **6.05-hour gap** (23:45 -> 05:48), then **one continuous ~10.9 h session** Apr 25 05:48-16:40 UTC |
| Snapshot cadence | 60 s poll cycles (p50 = p90 = 60 s, p99 = 62 s); 654 distinct poll timestamps |
| Snapshots per ticker | 2,366 tickers with 300-999 snaps; 613 with 60-299; 512 with <60 |
| `category` column | **NULL on all rows** — categories below are derived from ticker prefixes |
| Two-sided quotes | 1,383,898 rows (88%); 189,173 rows lack a usable bid/ask |
| Spread distribution | p25 = 2c, **p50 = 4c**, p75 = 9c, p90 = 29c; 46% of quoted rows <= 3c, 61% <= 5c |
| Liquidity | 1.13M trades / 185M contracts on Apr 25 (trades table) |
| Universe mismatch | Only **2,230 of 82,271** trade tickers have snapshots. The poller filters (24h vol >= 1, close <= 90 d, no multivariate). The *most*-traded markets (live IPL/Bundesliga games, 10k-23k trades each) have **zero snapshots** — the fastest intraday markets are invisible to this backtest. |
| Intraday settlements | **0** tickers have `close_time` inside the data window — no settlement effects; open trades truncate at end of data |

**Consequences:** "train on first 60% of days / test on last 40%" is impossible — there is one day. I used a 60/40 **time split of the single session** (train < 12:19 UTC <= test). Daily Sharpe is not computable; I report per-trade t-stat and raw (non-annualized) hourly Sharpe instead. "Top-5-day concentration" is replaced by top-5-ticker concentration.

## 2. Definitions reused from the pulse repo

From `backend/pulse/detectors.py` / `config.py` (read-only reference):

- **Spike = `price_jump` detector**: `last_price` first-vs-last move >= X cents within a trailing **15-min** window (`PRICE_JUMP_MIN_CENTS = 5`, `PRICE_JUMP_WINDOW_MIN = 15`).
- **Volume evidence**: window volume delta >= **100 contracts** (pulse `VOLUME_SPIKE_MIN_VOL`).
- The repo contains **no prior fade/backtest code** — only detectors. The "spike-fade" trading logic here is new but built on the repo's spike definition so results are comparable.

## 3. Backtest rules (honesty constraints)

- **Causality**: signal at snapshot *t* uses only data <= *t*; entry executes at the **next** poll snapshot (>= 60 s later, <= 3 min or the signal is skipped).
- **Execution**: always at the quoted price on the **wrong side** — fade an up-spike by selling YES at `yes_bid`; fade a down-spike by buying YES at `yes_ask`. Exits also cross the spread. `last_price` is never an execution price.
- **Entry gates**: valid two-sided quote (1 <= bid < ask <= 99), spread <= threshold, mid in [5, 95] (skip pinned markets), window volume >= 100.
- **Sizing**: `min(50, 10% of observed window volume)` contracts.
- **Fees**: taker fee per execution, `ceil_to_cent(0.07 x C x P x (1-P))`, applied on entry AND exit. Verified against Kalshi's July-2026 fee schedule (kalshi.com/fee-schedule; maker coefficient is now 0.0175, irrelevant here since we always take).
- **Exits** (first hit): reversion target = 50% of observed spike magnitude; time stop (grid); end of data (no market closes in-window). Per-ticker 15-min cooldown; one position per ticker.

## 4. Pre-declared grid — ALL 12 combos (nothing hidden)

Fixed: window = 15 min, min window vol = 100, retrace target = 50%, size = min(50, 10% window vol).
Grid: X in {5, 10} cents x max spread in {3, 5} cents x hold in {30, 60, 120} min.

| X | spread<= | hold | IN-SAMPLE n | IS net $ | IS t | HELD-OUT n | HO net $ | HO t |
|---|---|---|---|---|---|---|---|---|
| 5 | 3 | 30 | 26 | -45.59 | -4.10 | 22 | -36.37 | -6.06 |
| 5 | 3 | 60 | 25 | -31.65 | -3.25 | 20 | -30.12 | -5.10 |
| 5 | 3 | 120 | 23 | -21.03 | -2.18 | 20 | -33.95 | -4.60 |
| 5 | 5 | 30 | 41 | -77.91 | -6.38 | 37 | -62.99 | -9.74 |
| 5 | 5 | 60 | 39 | -61.45 | -5.48 | 35 | -67.71 | -7.61 |
| **5** | **5** | **120** | **36** | **-52.01** | **-4.50** | **33** | **-65.64** | **-7.99** |
| 10 | 3 | 30 | 9 | -16.32 | -2.03 | 5 | -3.38 | -1.10 |
| 10 | 3 | 60 | 8 | -11.51 | -1.77 | 5 | -3.66 | -1.16 |
| 10 | 3 | 120 | 8 | -14.11 | -1.41 | 5 | -4.14 | -1.26 |
| 10 | 5 | 30 | 12 | -27.66 | -3.13 | 12 | -14.98 | -3.58 |
| 10 | 5 | 60 | 11 | -22.85 | -2.96 | 11 | -24.50 | -3.78 |
| 10 | 5 | 120 | 11 | -21.93 | -2.08 | 10 | -19.15 | -5.01 |

**Every cell is negative — both segments, all combos.** Bold row = walk-forward selection (best in-sample t-stat with n >= 30; selection used train data only). The held-out column for that row is the honest out-of-sample number.

## 5. Selected combo (X=5, spread<=5, hold=120m) — held-out detail

| Metric | Held-out (last 40%) | In-sample (first 60%) |
|---|---|---|
| Trades | 33 | 36 |
| Net P&L | **-$65.64** | -$52.01 |
| Gross (before fees) | -$37.23 | (also negative) |
| Fees | $28.41 | — |
| Win rate | 3.0% | — |
| Avg / trade | -$1.99 | -$1.44 |
| t-stat | -7.99 | -4.50 |
| Hourly Sharpe (raw, not annualized) | -2.0 | — |
| Max drawdown (cum P&L) | $61.88 | — |

Exit reasons (held-out): target 1 (+$0.62), time_stop 11 (-$25.43), end_of_data 21 (-$40.83). The 50%-retrace target was reached **once in 33 trades** — spikes did not revert. 21/33 trades truncated at session end (a caveat of hold=120m on an 11-h session), but shorter holds (30/60m rows above) lost *more*, so truncation is not rescuing a hidden edge.

Per-category (held-out; prefix-derived since `category` is NULL):

| Category | n | Net $ | Win rate | t |
|---|---|---|---|---|
| Sports | 20 | -36.57 | 5% | -6.23 |
| Other | 11 | -25.01 | 0% | -4.50 |
| Politics/Media | 2 | -4.06 | 0% | -1.61 |

Not category-specific: negative everywhere it fired.

Concentration: top-5 tickers = 34% of absolute P&L (no single blow-up drives the result; losses are broad — largest single ticker -$6.16).

## 6. Randomized-entry control (the strategy must beat this; it doesn't)

200 reps x 33 trades each, drawn uniformly from all eligible entry points in the held-out segment (same gates: tight spread, valid quote, mid 5-95, window vol >= 100), random direction, **identical sizing, exits, and fee model**.

| | Net $ per 33 trades |
|---|---|
| Control mean | -41.35 |
| Control p5 / p95 | -54.06 / -32.00 |
| **Strategy** | **-65.64 (1st percentile)** |

The control quantifies pure cost drag (~-$1.25/trade from crossing a <=5c spread twice + taker fees). The strategy loses ~**$0.74/trade more than cost drag** — the fade direction has *negative* alpha. Symmetrically, that implies spike-continuation had positive gross alpha over this session.

## 7. Caveats (read before believing anything)

1. **One session.** ~11 continuous hours on 2026-04-25 (retention pruning: snapshots kept 48 h). The 60/40 "walk-forward" is a time split of a single day; no cross-day generalization is possible. A real verdict needs weeks of data.
2. **60 s cadence.** Spikes are seen up to 60 s late and filled >= 60 s after that. Any reversion completing inside 1-2 minutes is invisible and uncapturable at this cadence — this backtest cannot rule out a faster fade edge on streaming data.
3. **Top-of-book only, no depth.** Fills assumed at the quoted price up to min(50, 10% window volume). That is *optimistic*; realistic fills would make results worse, which only strengthens the negative verdict.
4. **Universe bias.** Snapshots cover 3,222 poller-filtered tickers; the busiest live-game markets (IPL, etc., 10k+ trades) have no snapshots at all. The strategy was never tested on the fastest markets.
5. **Small n.** 33 held-out trades. But the sign is consistent across all 12 combos, both segments, and the control comparison — the conclusion does not rest on one cell.
6. `category` is NULL in the DB; category table uses ticker-prefix heuristics.
7. No market settled in-window; 21/33 held-out trades exited at end of data at quoted prices.
8. Fee model is the **July-2026** schedule (taker ceil(0.07*C*P*(1-P)) per side). April-2026 fees may have differed slightly, but gross P&L is negative even at zero fees, so the verdict is fee-insensitive.

## 8. Bottom line

Fading 5-15c/15-min spikes at quoted prices on this data is **worse than random entries with the same costs**: the spikes were informative moves that continued, not noise that reverted. The prior "spike-fade passing gate" paper result does not survive quoted-price execution + taker fees on this dataset. Do not deploy. If anything deserves a follow-up on richer (multi-day, streaming) data, it is spike-**continuation**, and a maker-style (resting order) fade variant that avoids the double spread-cross — both untested here.
