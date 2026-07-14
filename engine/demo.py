"""Demo: generate 50 synthetic days (mixed random walks + scripted scenarios),
write them as per-day parquet + universe file, run ExampleFade through the
runner, and print the resulting report path.

Run:  .venv/Scripts/python engine/demo.py
"""
from __future__ import annotations

from datetime import date as Date, timedelta
from pathlib import Path

import polars as pl

from runner import run_directory
from strategies.example_fade import ExampleFade
from synthetic import (gap_and_go_day, gap_up_fade_day, halt_chain_day,
                       random_walk_day, ssr_trigger_day)

HERE = Path(__file__).parent
DATA = HERE / "demo_data"
OUT = HERE / "out"

GENS = [gap_up_fade_day, gap_and_go_day, halt_chain_day, ssr_trigger_day,
        random_walk_day]


def build_dataset(n_days: int = 50) -> None:
    (DATA / "bars").mkdir(parents=True, exist_ok=True)
    rows = []
    d = Date(2024, 1, 2)
    for i in range(n_days):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        gen = GENS[i % len(GENS)]
        bars, ctx = gen(ticker="SYN", d=d, seed=10_000 + i)
        bars.drop("premarket", "rth").write_parquet(DATA / "bars" / f"{d}.parquet")
        rows.append({"date": d, "ticker": "SYN", "prev_close": ctx.prev_close,
                     "ssr_active": ctx.ssr_active})
        d += timedelta(days=1)
    pl.DataFrame(rows).write_parquet(DATA / "universe.parquet")


if __name__ == "__main__":
    build_dataset(50)
    regimes = {"jan": (Date(2024, 1, 1), Date(2024, 1, 31)),
               "feb-mar": (Date(2024, 2, 1), Date(2024, 3, 31))}
    trades, m = run_directory(DATA, ExampleFade, OUT,
                              strategy_name="example_fade (synthetic 50d)",
                              seed=42, regimes=regimes)
    print(f"days run: 50   trades: {m['n_trades']}")
    print(f"gross {m['gross_pnl']:.2f}  net {m['net_pnl']:.2f}  "
          f"fees {m['total_fees']:.2f}")
    print(f"wrote {OUT / 'trades.parquet'} and {OUT / 'REPORT.md'}")
