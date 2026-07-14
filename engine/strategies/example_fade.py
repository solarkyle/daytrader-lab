"""Trivial plumbing-proof strategy: short at the open, cover at the close.

The Stonks-Capital 'OPB' baseline shape: at premarket end, place a market
short (fills on the 09:30 bar with full pessimistic frictions, locate fee,
locate-availability roll, SSR rules); the engine's forced EOD flat covers it
at the last bar's close. A protective stop rides above the open.
"""
from __future__ import annotations

from strategies.base import Strategy


class ExampleFade(Strategy):
    def __init__(self, stop_pct: float = 0.30, risk_frac_stop: float | None = None):
        self.stop_pct = stop_pct
        self._stopped: set[str] = set()

    def on_premarket_end(self, api, ticker, ctx) -> None:
        ref = ctx.pm_high or ctx.prev_close
        if ref <= 0:
            return
        stop = ref * (1 + self.stop_pct)
        qty = api.size(ref, stop)
        if qty >= 1:
            api.enter(ticker, "sell", qty, kind="market", tag="opb_short")

    def on_bar(self, api, ticker, bar) -> None:
        if api.position(ticker) < 0 and ticker not in self._stopped:
            self._stopped.add(ticker)
            api.exit_stop(ticker, api.entry_price(ticker) * (1 + self.stop_pct),
                          tag="wide_stop")
        # cover-at-close is the engine's forced EOD flat
