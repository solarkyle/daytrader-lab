"""GATE H: zero-edge test — on 200 seeded random-walk tapes a random strategy
must earn ~zero at frictionless reference prices and strictly lose net of
costs. Net P&L must never be systematically positive."""
from __future__ import annotations

import numpy as np

from runner import run_days
from strategies.base import Strategy
from synthetic import MINUTES_PM, random_walk_day


class RandomTrader(Strategy):
    """Enters long or short at a random RTH minute, exits 30 bars later."""

    def __init__(self, seed: int):
        rng = np.random.default_rng(seed)
        self.entry_i = int(rng.integers(MINUTES_PM + 5, MINUTES_PM + 300))
        self.side = "buy" if rng.random() < 0.5 else "sell"
        self.i = -1

    def on_bar(self, api, ticker, bar) -> None:
        self.i += 1
        if self.i == self.entry_i:
            api.enter(ticker, self.side, 200, tag="random")
        elif self.i == self.entry_i + 30 and api.position(ticker) != 0:
            api.exit_market(ticker, tag="random_exit")


def test_zero_edge_random_walks():
    n_tapes = 200
    days = [dict([ (f"T{i}", random_walk_day(ticker=f"T{i}", seed=1000 + i)) ])
            for i in range(n_tapes)]
    # rebuild as {ticker: (bars, ctx)}
    days = [{tk: v for tk, v in d.items()} for d in days]
    seeds = iter(range(n_tapes))
    trades, results = run_days(days, lambda: RandomTrader(next(seeds)), seed=5)

    assert trades.height > 100, "too few trades for the test to mean anything"
    gross_ref = trades["gross_ref"].to_numpy()
    net = trades["net"].to_numpy()
    gross = trades["gross"].to_numpy()
    fees = trades["fees"].to_numpy()

    # accounting identity: net = gross - fees, exactly
    assert np.allclose(net, gross - fees)
    # frictionless P&L is statistically zero (4-sigma band on the mean)
    se = gross_ref.std(ddof=1) / np.sqrt(gross_ref.size)
    assert abs(gross_ref.mean()) < 4 * se, (
        f"random-walk frictionless P&L not ~0: mean={gross_ref.mean():.2f}, se={se:.2f}")
    # net is ~= -costs: mean friction per trade, within a 4-sigma noise band
    friction = gross_ref - net          # spread + slippage + commissions + locate
    assert friction.min() > 0, "friction must always be a cost"
    assert abs(net.mean() + friction.mean()) < 4 * se
    # and never systematically positive
    assert net.mean() < 0
    assert net.sum() < 0
    t_net = net.mean() / (net.std(ddof=1) / np.sqrt(net.size))
    assert t_net < -2, f"costs should make random trading reliably negative (t={t_net:.1f})"
