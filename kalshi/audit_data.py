"""Data audit for pulse.db before backtesting spike-fade.

Read-only. Reports: time span, snapshot cadence, categories, spread
distribution, liquidity (volume deltas), gaps/staleness.
"""
from __future__ import annotations

import json
import os
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

# Point PULSE_DB_URI at your own pulse.db capture (SQLite, read-only).
DB_URI = os.environ.get("PULSE_DB_URI", "file:pulse.db?mode=ro")
OUT = Path(__file__).parent / "audit_results.json"


def iso(ts: int | None) -> str:
    if ts is None:
        return "None"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def main() -> None:
    conn = sqlite3.connect(DB_URI, uri=True)
    conn.row_factory = sqlite3.Row
    res: dict = {}

    # --- Time span ---
    for table in ("market_snapshots", "trades", "events"):
        r = conn.execute(f"SELECT MIN(ts) a, MAX(ts) b, COUNT(*) n FROM {table}").fetchone()
        res[f"{table}_span"] = {"min_ts": r["a"], "max_ts": r["b"], "rows": r["n"],
                                "min_iso": iso(r["a"]), "max_iso": iso(r["b"]),
                                "days": round((r["b"] - r["a"]) / 86400, 2) if r["a"] else None}
        print(table, res[f"{table}_span"])

    # --- Rows per UTC day (snapshots) ---
    rows = conn.execute(
        "SELECT date(ts,'unixepoch') d, COUNT(*) n, COUNT(DISTINCT ticker) t "
        "FROM market_snapshots GROUP BY d ORDER BY d").fetchall()
    res["snapshots_per_day"] = [{"day": r["d"], "rows": r["n"], "tickers": r["t"]} for r in rows]
    print("\nSnapshots per day:")
    for r in res["snapshots_per_day"]:
        print(f"  {r['day']}: {r['rows']:>8} rows, {r['tickers']:>6} tickers")

    # --- Distinct snapshot timestamps -> poll cycles & gaps ---
    ts_rows = conn.execute(
        "SELECT DISTINCT ts FROM market_snapshots ORDER BY ts").fetchall()
    all_ts = [r["ts"] for r in ts_rows]
    res["distinct_poll_ts"] = len(all_ts)
    gaps = []
    for a, b in zip(all_ts, all_ts[1:]):
        if b - a > 300:  # gap > 5 min between poll cycles
            gaps.append({"from": iso(a), "to": iso(b), "gap_min": round((b - a) / 60, 1)})
    res["poll_gaps_gt5min"] = gaps
    deltas = [b - a for a, b in zip(all_ts, all_ts[1:])]
    if deltas:
        deltas_sorted = sorted(deltas)
        res["poll_delta_sec"] = {
            "p50": deltas_sorted[len(deltas) // 2],
            "p90": deltas_sorted[int(len(deltas) * 0.9)],
            "p99": deltas_sorted[int(len(deltas) * 0.99)],
            "max": deltas_sorted[-1]}
    print(f"\nDistinct poll timestamps: {len(all_ts)}")
    print("Poll cadence deltas (sec):", res.get("poll_delta_sec"))
    print(f"Gaps > 5 min: {len(gaps)}")
    for g in gaps[:20]:
        print("  ", g)

    # --- Per-ticker cadence (sample: how many snapshots per ticker) ---
    r = conn.execute(
        "SELECT COUNT(*) n FROM (SELECT ticker FROM market_snapshots "
        "GROUP BY ticker)").fetchone()
    res["distinct_tickers"] = r["n"]
    rows = conn.execute(
        "SELECT cnt, COUNT(*) tickers FROM (SELECT ticker, COUNT(*) cnt "
        "FROM market_snapshots GROUP BY ticker) "
        "GROUP BY CASE WHEN cnt<10 THEN 0 WHEN cnt<60 THEN 1 WHEN cnt<300 THEN 2 "
        "WHEN cnt<1000 THEN 3 ELSE 4 END, 1 ORDER BY cnt").fetchall()
    # simpler: bucket in python
    rows = conn.execute(
        "SELECT ticker, COUNT(*) cnt FROM market_snapshots GROUP BY ticker").fetchall()
    buckets = Counter()
    for r2 in rows:
        c = r2["cnt"]
        b = "<10" if c < 10 else "10-59" if c < 60 else "60-299" if c < 300 else \
            "300-999" if c < 1000 else ">=1000"
        buckets[b] += 1
    res["snapshots_per_ticker_buckets"] = dict(buckets)
    print(f"\nDistinct tickers: {res['distinct_tickers']}")
    print("Snapshots-per-ticker buckets:", dict(buckets))

    # --- Categories ---
    rows = conn.execute(
        "SELECT category, COUNT(*) n, COUNT(DISTINCT ticker) t FROM market_snapshots "
        "GROUP BY category ORDER BY n DESC").fetchall()
    res["categories"] = [{"category": r["category"], "rows": r["n"], "tickers": r["t"]}
                         for r in rows]
    print("\nCategories:")
    for r in res["categories"]:
        print(f"  {str(r['category']):<28} rows={r['rows']:>8} tickers={r['tickers']:>6}")

    # --- Spread distribution (latest 200k snapshots with both quotes) ---
    rows = conn.execute(
        "SELECT yes_ask - yes_bid s FROM market_snapshots "
        "WHERE yes_bid IS NOT NULL AND yes_ask IS NOT NULL "
        "AND yes_bid > 0 AND yes_ask < 100 AND yes_ask >= yes_bid").fetchall()
    spreads = sorted(r["s"] for r in rows)
    n = len(spreads)
    if n:
        res["spread_dist"] = {
            "n_valid_quote_rows": n,
            "p10": spreads[int(n * .1)], "p25": spreads[int(n * .25)],
            "p50": spreads[n // 2], "p75": spreads[int(n * .75)],
            "p90": spreads[int(n * .9)], "p99": spreads[int(n * .99)],
            "share_le_2": round(sum(1 for s in spreads if s <= 2) / n, 4),
            "share_le_3": round(sum(1 for s in spreads if s <= 3) / n, 4),
            "share_le_5": round(sum(1 for s in spreads if s <= 5) / n, 4)}
    r = conn.execute(
        "SELECT COUNT(*) n FROM market_snapshots "
        "WHERE yes_bid IS NULL OR yes_ask IS NULL OR yes_bid <= 0 OR yes_ask >= 100").fetchone()
    res["rows_without_two_sided_quote"] = r["n"]
    print("\nSpread distribution (cents), two-sided quotes only:", res.get("spread_dist"))
    print("Rows without full two-sided quote (bid<=0 or ask>=100 or NULL):",
          res["rows_without_two_sided_quote"])

    # --- Liquidity: trades table stats ---
    rows = conn.execute(
        "SELECT date(ts,'unixepoch') d, COUNT(*) n, SUM(count) c FROM trades "
        "GROUP BY d ORDER BY d").fetchall()
    res["trades_per_day"] = [{"day": r["d"], "trades": r["n"], "contracts": r["c"]} for r in rows]
    print("\nTrades per day:")
    for r in res["trades_per_day"]:
        print(f"  {r['day']}: {r['trades']:>8} trades, {r['contracts']:>10} contracts")

    # --- last_price vs quotes sanity ---
    r = conn.execute(
        "SELECT COUNT(*) n FROM market_snapshots WHERE last_price IS NULL").fetchone()
    res["null_last_price"] = r["n"]

    OUT.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
    print(f"\nWrote {OUT}")
    conn.close()


if __name__ == "__main__":
    main()
