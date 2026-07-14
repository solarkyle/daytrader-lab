"""GATE H: lookahead shift-audit — decisions at bar t are identical when all
bars after t are perturbed."""
from __future__ import annotations

import numpy as np
import polars as pl

from sim import DaySimulator
from strategies.base import Strategy
from synthetic import random_walk_day


class Momentum(Strategy):
    """History-only decisions: buy after 3 rising closes, exit after 2 falling."""

    def __init__(self):
        self.closes: list[float] = []

    def on_bar(self, api, ticker, bar) -> None:
        self.closes.append(bar.close)
        c = self.closes
        if not bar.rth:
            return
        if api.position(ticker) == 0 and len(c) >= 3 and c[-1] > c[-2] > c[-3]:
            api.enter(ticker, "buy", 100, tag="mom")
        elif api.position(ticker) > 0 and len(c) >= 2 and c[-1] < c[-2]:
            api.exit_market(ticker, tag="mom_exit")


def _perturb_after(bars: pl.DataFrame, cutoff_idx: int) -> pl.DataFrame:
    rng = np.random.default_rng(999)
    n = bars.height
    factor = np.ones(n)
    factor[cutoff_idx + 1:] = rng.uniform(0.7, 1.4, n - cutoff_idx - 1)
    return bars.with_columns(
        *[(pl.col(c) * pl.Series(factor)).alias(c)
          for c in ("open", "high", "low", "close")])


def test_decisions_identical_when_future_perturbed():
    bars, ctx = random_walk_day(seed=42)
    cutoff_idx = 450
    cutoff_ts = bars["ts"][cutoff_idx]

    logs = []
    for tape in (bars, _perturb_after(bars, cutoff_idx)):
        sim = DaySimulator({ctx.ticker: (tape, ctx)}, Momentum(), seed=7)
        sim.run()
        logs.append([e for e in sim.order_log if e[0] <= cutoff_ts])
    assert logs[0] == logs[1], "orders up to cutoff changed when future bars perturbed"
    assert len(logs[0]) > 5, "audit vacuous — strategy never traded before cutoff"
