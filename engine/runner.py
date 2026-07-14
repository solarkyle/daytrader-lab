"""Walk per-day parquet bar files + a universe file, run a strategy over each
day, aggregate metrics, write trades.parquet + REPORT.md.

Layout expected in data_dir:
  bars/YYYY-MM-DD.parquet   canonical bar columns (see schema.BAR_SCHEMA)
  universe.parquet          date, ticker, prev_close [, float_shares,
                            catalyst, ssr_active]
"""
from __future__ import annotations

from datetime import date as Date
from pathlib import Path
from typing import Callable

import polars as pl

from fills import FillConfig
from metrics import compute_metrics, format_report, regime_split, trades_to_frame
from risk import RiskConfig
from schema import DayContext, context_from_bars, normalize_bars
from sim import DayResult, DaySimulator


def run_days(days: list[dict[str, tuple[pl.DataFrame, DayContext]]],
             strategy_factory: Callable[[], object],
             fill_cfg: FillConfig | None = None,
             risk_cfg: RiskConfig | None = None,
             seed: int = 0) -> tuple[pl.DataFrame, list[DayResult]]:
    """Run a fresh strategy instance over each day dict. Returns (trades, results)."""
    results: list[DayResult] = []
    for i, day_data in enumerate(days):
        sim = DaySimulator(day_data, strategy_factory(),
                           fill_cfg=fill_cfg, risk_cfg=risk_cfg, seed=seed + i)
        results.append(sim.run())
    trades = trades_to_frame([t for r in results for t in r.trades])
    return trades, results


def load_universe(path: Path) -> pl.DataFrame:
    u = pl.read_parquet(path)
    for col, default in (("float_shares", None), ("catalyst", False),
                         ("ssr_active", False)):
        if col not in u.columns:
            u = u.with_columns(pl.lit(default).alias(col))
    return u


def run_directory(data_dir: str | Path, strategy_factory: Callable[[], object],
                  out_dir: str | Path, *, strategy_name: str = "strategy",
                  fill_cfg: FillConfig | None = None,
                  risk_cfg: RiskConfig | None = None, seed: int = 0,
                  regimes: dict[str, tuple[Date, Date]] | None = None,
                  ) -> tuple[pl.DataFrame, dict]:
    data_dir, out_dir = Path(data_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    universe = load_universe(data_dir / "universe.parquet")
    bar_files = sorted((data_dir / "bars").glob("*.parquet"))
    days: list[dict[str, tuple[pl.DataFrame, DayContext]]] = []
    day_logs: list[str] = []
    for f in bar_files:
        d = Date.fromisoformat(f.stem)
        cands = universe.filter(pl.col("date") == d)
        if cands.height == 0:
            continue
        bars = normalize_bars(pl.read_parquet(f))
        day_data: dict[str, tuple[pl.DataFrame, DayContext]] = {}
        for row in cands.iter_rows(named=True):
            tk = row["ticker"]
            tk_bars = bars.filter(pl.col("ticker") == tk)
            if tk_bars.height == 0:
                day_logs.append(f"{d} {tk}: in universe but no bars — skipped")
                continue
            ctx = context_from_bars(
                tk_bars, tk, prev_close=float(row["prev_close"]),
                float_shares=row.get("float_shares"),
                catalyst=bool(row.get("catalyst") or False),
                ssr_active=bool(row.get("ssr_active") or False))
            day_data[tk] = (tk_bars, ctx)
        if day_data:
            days.append(day_data)
    trades, results = run_days(days, strategy_factory, fill_cfg, risk_cfg, seed)
    for r in results:
        day_logs.extend(f"{r.date}: {line}" for line in r.log)

    m = compute_metrics(trades, n_days=len(days))
    regimes_out = regime_split(trades, regimes) if regimes and trades.height else None
    if trades.height:
        trades.write_parquet(out_dir / "trades.parquet")
    extra = ["## Simulator log (fills/locates/halts/kill-switch)", ""]
    extra += [f"- {line}" for line in day_logs[:200]] or ["- (empty)"]
    report = format_report(strategy_name, m, regimes_out, extra_lines=extra)
    (out_dir / "REPORT.md").write_text(report, encoding="utf-8")
    return trades, m
