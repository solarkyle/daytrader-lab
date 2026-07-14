"""Shared test fixtures: scripted tapes and scripted strategies."""
from __future__ import annotations

from datetime import date as Date, datetime, time, timedelta

import polars as pl

from schema import DayContext, normalize_bars
from strategies.base import Strategy

D = Date(2024, 3, 5)


def flat_tape(ticker: str = "TST", price: float = 10.0, volume: float = 1_000_000,
              d: Date = D, n: int = 390, start: time = time(9, 30),
              halted_idx: set[int] | None = None,
              skip_idx: set[int] | None = None,
              prices: list[float] | None = None) -> pl.DataFrame:
    """Scripted RTH-only tape. open=high=low=close=price unless `prices`
    gives per-bar closes (then open = previous close, high/low envelope)."""
    rows = []
    t0 = datetime.combine(d, start)
    prev = prices[0] if prices else price
    for i in range(n):
        c = prices[i] if prices else price
        if skip_idx and i in skip_idx:
            prev = c        # price moves during the gap; reopen opens there
            continue
        o = prev
        rows.append({
            "ticker": ticker, "ts": t0 + timedelta(minutes=i),
            "open": o, "high": max(o, c), "low": min(o, c), "close": c,
            "volume": volume, "halted": bool(halted_idx and i in halted_idx),
        })
        prev = c
    return normalize_bars(pl.DataFrame(rows))


def ctx_for(ticker: str = "TST", prev_close: float = 10.0,
            pm_volume: float = 50_000_000, ssr_active: bool = False,
            d: Date = D) -> DayContext:
    return DayContext(ticker=ticker, date=d, prev_close=prev_close,
                      pm_high=prev_close, pm_low=prev_close,
                      pm_volume=pm_volume, pm_dollar_volume=pm_volume * prev_close,
                      ssr_active=ssr_active)


class ScriptedStrategy(Strategy):
    """Executes (bar_index, callable(api, ticker, bar)) actions on RTH bars."""

    def __init__(self, actions: dict[int, callable]):
        self.actions = actions
        self.i = -1

    def on_bar(self, api, ticker, bar) -> None:
        if not bar.rth:
            return
        self.i += 1
        act = self.actions.get(self.i)
        if act:
            act(api, ticker, bar)
