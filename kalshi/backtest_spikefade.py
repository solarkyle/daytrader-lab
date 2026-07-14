"""Event-driven backtest of the spike-fade strategy on local Kalshi tick data.

Strategy: when last_price moves >= X cents within a Y-minute window on real
volume (the pulse repo's `price_jump` detector definition: first-vs-last price
in window, PRICE_JUMP_MIN_CENTS=5, PRICE_JUMP_WINDOW_MIN=15), FADE the move:
  - spike UP   -> sell YES at the quoted bid (taker)
  - spike DOWN -> buy  YES at the quoted ask (taker)
Exit on 50%-of-spike reversion target, time stop, or end of data. Taker fee
(ceil(0.07*C*P*(1-P)), verified July-2026 schedule) on both sides.

Honesty rules implemented:
  - decisions at time t use only snapshots with ts <= t
  - entry executes at the NEXT poll snapshot after the signal (no same-tick fill)
  - entries/exits always at the quoted price on the WRONG side (cross spread)
  - size capped vs observed window volume
  - walk-forward: thresholds picked on first 60% of session time, reported on
    the held-out last 40% (data spans only ONE ~11h session — see REPORT.md)
  - randomized-entry control with identical cost/exit model

DB opened read-only (URI mode=ro). Writes only into this directory.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from fees import taker_fee

# Point PULSE_DB_URI at your own pulse.db capture (SQLite, read-only).
DB_URI = os.environ.get("PULSE_DB_URI", "file:pulse.db?mode=ro")
HERE = Path(__file__).parent
TRADES_OUT = HERE / "trades_out.json"
RESULTS_OUT = HERE / "results.json"

# ---------------------------------------------------------------------------
# Pre-declared parameter grid (12 combos, fixed BEFORE looking at results)
# ---------------------------------------------------------------------------
SPIKE_X_CENTS = [5, 10]          # min |move| in window (pulse default = 5)
SPREAD_MAX = [3, 5]              # max quoted spread (cents) to enter
HOLD_MIN = [30, 60, 120]         # time stop (minutes)
GRID = [(x, s, h) for x in SPIKE_X_CENTS for s in SPREAD_MAX for h in HOLD_MIN]

# Fixed (not tuned) parameters — declared up front:
WINDOW_MIN = 15                  # pulse PRICE_JUMP_WINDOW_MIN
MIN_WINDOW_VOL = 100             # contracts traded in window (pulse VOLUME_SPIKE_MIN_VOL)
MIN_WINDOW_SNAPS = 8             # require a reasonably full window (poll = 60s)
SIZE_CAP = 50                    # max contracts per trade
SIZE_FRAC = 0.10                 # <= 10% of observed window volume
RETRACE_FRAC = 0.5               # profit target = 50% of spike magnitude
ENTRY_MAX_DELAY_S = 180          # signal must fill within 3 min or is skipped
COOLDOWN_S = 15 * 60             # per-ticker cooldown after signal/exit
PRICE_MIN, PRICE_MAX = 5, 95     # skip pinned markets
TRAIN_FRAC = 0.60
N_CONTROL_REPS = 200
CONTROL_SEED = 20260712

# Coarse category from ticker prefix (market_snapshots.category is NULL).
CATEGORY_RULES = [
    (("KXNBA", "KXNHL", "KXNFL", "KXMLB", "KXWNBA", "KXPGA", "KXDPWORLD",
      "KXLIVGOLF", "KXNASCAR", "KXF1", "KXIPL", "KXEPL", "KXMLS", "KXBUNDES",
      "KXSERIEA", "KXLALIGA", "KXLIGUE", "KXUCL", "KXUEL", "KXWCGAME", "KXWC",
      "KXATP", "KXWTA", "KXUFC", "KXBOX", "KXCRICKET", "KXTEAMSIN", "KXSOCCER",
      "KXGOLF", "KXTENNIS", "KXHOCKEY"), "Sports"),
    (("KXBTC", "KXETH", "KXSOL", "KXDOGE", "KXXRP", "KXCRYPTO"), "Crypto"),
    (("KXCPI", "KXFED", "KXGDP", "KXJOBS", "KXPAYROLL", "KXRATE", "KXNASDAQ",
      "KXSP500", "KXINX", "KXRECESS", "KXTARIFF"), "Econ/Finance"),
    (("KXRT", "KXOSCAR", "KXGRAMMY", "KXEMMY", "KXBILLBOARD", "KXSPOTIFY",
      "KXBOXOFFICE", "KXSURVIVOR", "KXMOVIE", "KXALBUM", "KXSONG", "KXLOL",
      "KXCS2", "KXDOTA", "KXVAL", "KXESPORTS"), "Entertainment"),
    (("KXTRUMP", "KXPOTUS", "KXSENATE", "KXHOUSE", "KXGOV", "KXELECTION",
      "KXCABINET", "KXSCOTUS", "KXFOXNEWS", "KXMENTION", "KXPRES"), "Politics/Media"),
]


def categorize(ticker: str) -> str:
    for prefixes, cat in CATEGORY_RULES:
        for p in prefixes:
            if ticker.startswith(p):
                return cat
    if "MENTION" in ticker.split("-")[0]:
        return "Politics/Media"
    return "Other"


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_data():
    conn = sqlite3.connect(DB_URI, uri=True)
    cur = conn.execute(
        "SELECT ticker, ts, last_price, yes_bid, yes_ask, volume "
        "FROM market_snapshots ORDER BY ticker, ts")
    per: dict[str, dict[str, list]] = defaultdict(lambda: {"ts": [], "px": [], "bid": [], "ask": [], "vol": []})
    for tk, ts, px, bid, ask, vol in cur:
        d = per[tk]
        d["ts"].append(ts)
        d["px"].append(px if px is not None else np.nan)
        d["bid"].append(bid if bid is not None else np.nan)
        d["ask"].append(ask if ask is not None else np.nan)
        d["vol"].append(vol if vol is not None else np.nan)
    conn.close()
    out = {}
    for tk, d in per.items():
        if len(d["ts"]) < MIN_WINDOW_SNAPS + 2:
            continue
        out[tk] = {k: np.asarray(v, dtype=float) for k, v in d.items()}
        out[tk]["ts"] = np.asarray(d["ts"], dtype=np.int64)
    return out


# ---------------------------------------------------------------------------
# Signal detection (per ticker, causal)
# ---------------------------------------------------------------------------

def detect_signals(arr, x_cents: int):
    """Return list of (signal_idx, delta_cents, window_vol) — pulse-style
    first-vs-last move within the trailing WINDOW_MIN, on >= MIN_WINDOW_VOL."""
    ts, px, vol = arr["ts"], arr["px"], arr["vol"]
    n = len(ts)
    # index of first snapshot inside the trailing window for each i
    start = np.searchsorted(ts, ts - WINDOW_MIN * 60, side="left")
    delta = px - px[start]
    wvol = vol - vol[start]
    span_ok = (np.arange(n) - start) >= MIN_WINDOW_SNAPS
    cand = np.flatnonzero(
        span_ok & np.isfinite(delta) & (np.abs(delta) >= x_cents)
        & np.isfinite(wvol) & (wvol >= MIN_WINDOW_VOL))
    return [(int(i), float(delta[i]), float(wvol[i])) for i in cand]


# ---------------------------------------------------------------------------
# Trade simulation
# ---------------------------------------------------------------------------

def valid_quote(bid: float, ask: float) -> bool:
    return (np.isfinite(bid) and np.isfinite(ask)
            and 1 <= bid < ask <= 99)


def simulate_trade(arr, sig_idx: int, delta: float, wvol: float,
                   spread_max: int, hold_min: int):
    """Enter at the NEXT snapshot after the signal; exit on target/stop/EOD.
    Returns a trade dict or None if entry not plausible."""
    ts, bid, ask = arr["ts"], arr["bid"], arr["ask"]
    n = len(ts)
    sig_ts = ts[sig_idx]

    # --- entry at next snapshot(s) within ENTRY_MAX_DELAY_S ---
    e = None
    for j in range(sig_idx + 1, n):
        if ts[j] - sig_ts > ENTRY_MAX_DELAY_S:
            break
        b, a = bid[j], ask[j]
        if not valid_quote(b, a):
            continue
        if a - b > spread_max:
            break  # spread too wide right now -> signal not tradable
        mid = (a + b) / 2
        if not (PRICE_MIN <= mid <= PRICE_MAX):
            break
        e = j
        break
    if e is None:
        return None

    size = min(SIZE_CAP, int(SIZE_FRAC * wvol))
    if size < 1:
        return None

    short = delta > 0  # spiked up -> sell YES at bid
    entry_px = bid[e] if short else ask[e]  # wrong side of book
    entry_px = int(round(entry_px))
    retrace = max(1, int(math.ceil(RETRACE_FRAC * abs(delta))))
    stop_ts = ts[e] + hold_min * 60

    exit_px = None
    exit_ts = None
    reason = None
    last_valid = None  # (idx, px) fallback for end-of-data
    for j in range(e + 1, n):
        b, a = bid[j], ask[j]
        side_px = a if short else b  # price we'd exit at (cross spread)
        if not valid_quote(b, a):
            continue
        last_valid = (j, side_px)
        if short and a <= entry_px - retrace:
            exit_px, exit_ts, reason = a, ts[j], "target"
            break
        if not short and b >= entry_px + retrace:
            exit_px, exit_ts, reason = b, ts[j], "target"
            break
        if ts[j] >= stop_ts:
            exit_px, exit_ts, reason = side_px, ts[j], "time_stop"
            break
    if exit_px is None:
        if last_valid is None:
            return None
        j, side_px = last_valid
        exit_px, exit_ts, reason = side_px, ts[j], "end_of_data"
    exit_px = int(round(exit_px))

    pnl_cents = (entry_px - exit_px) if short else (exit_px - entry_px)
    gross = pnl_cents / 100.0 * size
    fee_in = taker_fee(size, entry_px)
    fee_out = taker_fee(size, exit_px)
    net = gross - fee_in - fee_out
    return {
        "sig_ts": int(sig_ts), "entry_ts": int(ts[e]), "exit_ts": int(exit_ts),
        "side": "short_yes" if short else "long_yes",
        "delta": delta, "size": size,
        "entry_px": entry_px, "exit_px": exit_px,
        "gross": round(gross, 2), "fees": round(fee_in + fee_out, 2),
        "net": round(net, 2), "reason": reason,
        "hold_s": int(exit_ts - ts[e]),
    }


def run_strategy(data, x_cents, spread_max, hold_min, seg_lo, seg_hi):
    """All trades whose SIGNAL falls in [seg_lo, seg_hi). Per-ticker cooldown."""
    trades = []
    for tk, arr in data.items():
        sigs = detect_signals(arr, x_cents)
        blocked_until = 0
        for idx, delta, wvol in sigs:
            sts = arr["ts"][idx]
            if not (seg_lo <= sts < seg_hi):
                continue
            if sts < blocked_until:
                continue
            tr = simulate_trade(arr, idx, delta, wvol, spread_max, hold_min)
            blocked_until = sts + COOLDOWN_S  # cooldown even on failed entry
            if tr is not None:
                tr["ticker"] = tk
                tr["category"] = categorize(tk)
                blocked_until = max(blocked_until, tr["exit_ts"] + COOLDOWN_S)
                trades.append(tr)
    trades.sort(key=lambda t: t["entry_ts"])
    return trades


# ---------------------------------------------------------------------------
# Randomized-entry control
# ---------------------------------------------------------------------------

def build_control_pool(data, spread_max, seg_lo, seg_hi):
    """Eligible (ticker, idx, wvol) entry points: valid tight quote, mid in
    range, real window volume — same gates as the strategy minus the spike."""
    pool = []
    for tk, arr in data.items():
        ts, bid, ask, vol = arr["ts"], arr["bid"], arr["ask"], arr["vol"]
        n = len(ts)
        start = np.searchsorted(ts, ts - WINDOW_MIN * 60, side="left")
        wvol = vol - vol[start]
        span_ok = (np.arange(n) - start) >= MIN_WINDOW_SNAPS
        mid = (bid + ask) / 2
        ok = (span_ok & (ts >= seg_lo) & (ts < seg_hi)
              & np.isfinite(bid) & np.isfinite(ask)
              & (bid >= 1) & (ask <= 99) & (ask > bid)
              & (ask - bid <= spread_max)
              & (mid >= PRICE_MIN) & (mid <= PRICE_MAX)
              & np.isfinite(wvol) & (wvol >= MIN_WINDOW_VOL))
        for i in np.flatnonzero(ok):
            if i + 1 < n:  # need a next snapshot to "fill" like the strategy
                pool.append((tk, int(i), float(wvol[i])))
    return pool


def run_control(data, pool, n_trades, spread_max, hold_min, rng):
    """One control rep: n_trades random entries, random direction, identical
    exit/cost model. Uses a synthetic |delta| equal to the grid X so the
    target logic matches the strategy's typical retrace."""
    if not pool or n_trades == 0:
        return 0.0, []
    picks = rng.choice(len(pool), size=n_trades, replace=len(pool) < n_trades)
    total = 0.0
    pnls = []
    for k in picks:
        tk, idx, wvol = pool[int(k)]
        direction = 1.0 if rng.random() < 0.5 else -1.0
        # synthetic spike of the median strategy magnitude (X cents)
        tr = simulate_trade(data[tk], idx, direction * CONTROL_DELTA,
                            wvol, spread_max, hold_min)
        if tr is not None:
            total += tr["net"]
            pnls.append(tr["net"])
    return total, pnls


CONTROL_DELTA = 6.0  # set to median |spike| later; module-level for simplicity


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def metrics(trades):
    if not trades:
        return {"n": 0, "net": 0.0, "gross": 0.0, "fees": 0.0, "win_rate": None,
                "avg": None, "t_stat": None, "sharpe_hourly": None,
                "max_dd": 0.0, "truncated": 0}
    pnls = np.array([t["net"] for t in trades])
    n = len(pnls)
    net = float(pnls.sum())
    gross = float(sum(t["gross"] for t in trades))
    fees = float(sum(t["fees"] for t in trades))
    wins = int((pnls > 0).sum())
    sd = float(pnls.std(ddof=1)) if n > 1 else 0.0
    t_stat = float(pnls.mean() / (sd / math.sqrt(n))) if sd > 0 else None
    # hourly Sharpe (only ~11h of data -> report raw, NOT annualized)
    hours = defaultdict(float)
    for t in trades:
        hours[t["entry_ts"] // 3600] += t["net"]
    hv = np.array(list(hours.values()))
    sharpe_h = float(hv.mean() / hv.std(ddof=1)) if len(hv) > 1 and hv.std(ddof=1) > 0 else None
    cum = np.cumsum(pnls)
    max_dd = float((np.maximum.accumulate(cum) - cum).max()) if n else 0.0
    return {"n": n, "net": round(net, 2), "gross": round(gross, 2),
            "fees": round(fees, 2), "win_rate": round(wins / n, 3),
            "avg": round(float(pnls.mean()), 3), "t_stat": round(t_stat, 2) if t_stat else None,
            "sharpe_hourly": round(sharpe_h, 2) if sharpe_h is not None else None,
            "max_dd": round(max_dd, 2),
            "truncated": sum(1 for t in trades if t["reason"] == "end_of_data")}


def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    t0 = time.time()
    print("Loading snapshots ...")
    data = load_data()
    all_ts = np.unique(np.concatenate([a["ts"] for a in data.values()]))
    split_ts = int(all_ts[int(len(all_ts) * TRAIN_FRAC)])
    lo, hi = int(all_ts[0]), int(all_ts[-1]) + 1
    print(f"{len(data)} tickers; span {iso(lo)} .. {iso(hi)}; "
          f"train < {iso(split_ts)} (60% of poll cycles)")

    results = {"split_ts": split_ts, "span": [lo, hi], "grid": []}
    per_combo_trades = {}
    for (x, s, h) in GRID:
        tr_train = run_strategy(data, x, s, h, lo, split_ts)
        tr_test = run_strategy(data, x, s, h, split_ts, hi)
        m_train, m_test = metrics(tr_train), metrics(tr_test)
        results["grid"].append({"x": x, "spread_max": s, "hold_min": h,
                                "train": m_train, "test": m_test})
        per_combo_trades[(x, s, h)] = (tr_train, tr_test)
        print(f"X={x:>2} spr<={s} hold={h:>3}m | train n={m_train['n']:>4} "
              f"net={m_train['net']:>9.2f} t={m_train['t_stat']} | "
              f"test n={m_test['n']:>4} net={m_test['net']:>9.2f} t={m_test['t_stat']}")

    # --- walk-forward selection: best TRAIN combo (t-stat, min 30 trades) ---
    def train_score(g):
        m = g["train"]
        if m["n"] < 30 or m["t_stat"] is None:
            return -1e9
        return m["t_stat"]
    best = max(results["grid"], key=train_score)
    bx, bs, bh = best["x"], best["spread_max"], best["hold_min"]
    results["selected"] = {"x": bx, "spread_max": bs, "hold_min": bh,
                           "criterion": "max train t-stat, n>=30"}
    tr_train, tr_test = per_combo_trades[(bx, bs, bh)]
    print(f"\nSelected on train: X={bx} spread<={bs} hold={bh}m")

    # --- held-out diagnostics for the selected combo ---
    sel = {"train": metrics(tr_train), "test": metrics(tr_test)}
    by_cat = defaultdict(list)
    for t in tr_test:
        by_cat[t["category"]].append(t)
    sel["test_by_category"] = {c: metrics(v) for c, v in sorted(by_cat.items())}
    by_tk = defaultdict(float)
    for t in tr_test:
        by_tk[t["ticker"]] += t["net"]
    top5 = sorted(by_tk.items(), key=lambda kv: -abs(kv[1]))[:5]
    tot = sum(t["net"] for t in tr_test)
    sel["test_top5_tickers"] = [{"ticker": k, "net": round(v, 2)} for k, v in top5]
    sel["test_top5_share_of_abs"] = (
        round(sum(abs(v) for _, v in top5) / max(1e-9, sum(abs(v) for v in by_tk.values())), 3)
        if by_tk else None)
    by_reason = defaultdict(list)
    for t in tr_test:
        by_reason[t["reason"]].append(t["net"])
    sel["test_by_exit_reason"] = {r: {"n": len(v), "net": round(sum(v), 2)}
                                  for r, v in sorted(by_reason.items())}
    results["selected_detail"] = sel

    # --- randomized-entry control on the TEST segment ---
    global CONTROL_DELTA
    deltas = [abs(t["delta"]) for t in tr_test] or [bx]
    CONTROL_DELTA = float(np.median(deltas))
    pool = build_control_pool(data, bs, split_ts, hi)
    rng = np.random.default_rng(CONTROL_SEED)
    n_tr = len(tr_test)
    ctrl_totals = []
    for _ in range(N_CONTROL_REPS):
        tot_c, _p = run_control(data, pool, n_tr, bs, bh, rng)
        ctrl_totals.append(tot_c)
    ctrl = np.array(ctrl_totals)
    strat_net = sel["test"]["net"]
    pctile = float((ctrl < strat_net).mean())
    results["control"] = {
        "pool_size": len(pool), "reps": N_CONTROL_REPS, "n_trades_per_rep": n_tr,
        "control_delta_used": CONTROL_DELTA,
        "mean": round(float(ctrl.mean()), 2), "std": round(float(ctrl.std(ddof=1)), 2),
        "p5": round(float(np.percentile(ctrl, 5)), 2),
        "p95": round(float(np.percentile(ctrl, 95)), 2),
        "strategy_net": strat_net,
        "strategy_percentile_vs_control": round(pctile, 3)}
    print(f"\nControl ({N_CONTROL_REPS} reps, {n_tr} trades each): "
          f"mean={ctrl.mean():.2f} p5={np.percentile(ctrl,5):.2f} "
          f"p95={np.percentile(ctrl,95):.2f} | strategy={strat_net:.2f} "
          f"(percentile {pctile:.3f})")

    RESULTS_OUT.write_text(json.dumps(results, indent=2), encoding="utf-8")
    TRADES_OUT.write_text(json.dumps(
        {"train": tr_train, "test": tr_test}, indent=1), encoding="utf-8")
    print(f"\nWrote {RESULTS_OUT} and {TRADES_OUT} in {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
