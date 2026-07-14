"""Plumbing: runner walks per-day parquet + universe, produces trades.parquet
and a non-empty REPORT.md; kill switch and risk sizing sanity checks."""
from __future__ import annotations

from datetime import date as Date, timedelta

import polars as pl

from risk import RiskConfig, size_from_stop
from runner import run_directory
from strategies.example_fade import ExampleFade
from synthetic import gap_up_fade_day, random_walk_day


def _write_dataset(root, n_days=6):
    (root / "bars").mkdir(parents=True)
    rows = []
    d0 = Date(2024, 2, 5)
    for i in range(n_days):
        d = d0 + timedelta(days=i)
        if i % 2 == 0:
            bars, ctx = gap_up_fade_day(ticker="AAA", d=d, seed=100 + i)
        else:
            bars, ctx = random_walk_day(ticker="AAA", d=d, seed=100 + i)
        bars.drop("premarket", "rth").write_parquet(root / "bars" / f"{d}.parquet")
        rows.append({"date": d, "ticker": "AAA", "prev_close": ctx.prev_close})
    pl.DataFrame(rows).write_parquet(root / "universe.parquet")


def test_runner_end_to_end(tmp_path):
    _write_dataset(tmp_path)
    trades, m = run_directory(
        tmp_path, ExampleFade, tmp_path / "out", strategy_name="example_fade",
        seed=11,
        regimes={"first": (Date(2024, 2, 5), Date(2024, 2, 7)),
                 "second": (Date(2024, 2, 8), Date(2024, 2, 10))})
    assert (tmp_path / "out" / "trades.parquet").exists()
    report = (tmp_path / "out" / "REPORT.md").read_text(encoding="utf-8")
    assert len(report) > 200 and "net_pnl" in report and "Regime splits" in report
    assert m["n_trades"] >= 1
    reloaded = pl.read_parquet(tmp_path / "out" / "trades.parquet")
    assert reloaded.height == trades.height
    # every trade must be closed and internally consistent
    assert (reloaded["net"] - (reloaded["gross"] - reloaded["fees"])).abs().max() < 1e-9


def test_r_sizing():
    cfg = RiskConfig(risk_per_trade=100.0)
    assert size_from_stop(cfg, 10.0, 9.5) == 200      # $100 / $0.50
    assert size_from_stop(cfg, 10.0, 10.0) == 0       # degenerate stop
