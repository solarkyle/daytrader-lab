"""GATE H: SSR state machine — short entries on SSR days fill only on uptick
bars (close > prev close) and only with probability 0.5; the -10% intraday
breach trips SSR for the rest of the day and flags the carry-out."""
from __future__ import annotations

import numpy as np

from fills import FillConfig
from sim import DaySimulator
from helpers import ScriptedStrategy, ctx_for, flat_tape

CFG = FillConfig(locate_available_prob=1.0)


def _sawtooth(n: int, base: float, amp: float) -> list[float]:
    return [base + (amp if i % 2 else 0.0) for i in range(n)]


def _upticks(prices: list[float]) -> set[int]:
    return {i for i in range(1, len(prices)) if prices[i] > prices[i - 1]}


def test_ssr_short_fills_only_on_upticks():
    prices = _sawtooth(390, 10.0, 0.10)          # alternating down/up closes
    tape = flat_tape(prices=prices)
    strat = ScriptedStrategy({
        1: lambda api, tk, bar: api.enter(tk, "sell", 100, tag="short"),
    })
    sim = DaySimulator({"TST": (tape, ctx_for(ssr_active=True))}, strat,
                       fill_cfg=CFG, seed=3)
    res = sim.run()
    entry_fills = [f for f in res.fills if f.side == "sell" and not f.is_exit]
    assert len(entry_fills) == 1
    up = _upticks(prices)
    bar_idx = (entry_fills[0].ts.hour - 9) * 60 + entry_fills[0].ts.minute - 30
    assert bar_idx in up, "SSR short filled on a non-uptick bar"
    assert bar_idx > 2, "0.5 fill probability never skipped an uptick (seed-dependent)"


def test_no_ssr_short_fills_immediately_even_on_downtick():
    prices = [10.0 - 0.001 * i for i in range(390)]   # every bar a downtick
    tape = flat_tape(prices=prices)
    strat = ScriptedStrategy({
        1: lambda api, tk, bar: api.enter(tk, "sell", 100, tag="short"),
    })
    sim = DaySimulator({"TST": (tape, ctx_for(ssr_active=False))}, strat,
                       fill_cfg=CFG, seed=3)
    res = sim.run()
    entry_fills = [f for f in res.fills if f.side == "sell" and not f.is_exit]
    assert len(entry_fills) == 1
    assert entry_fills[0].ts == tape["ts"][2], "non-SSR short must fill at once"


def test_intraday_10pct_drop_trips_ssr_and_carries_flag():
    # prev_close 10; price steps to 8.90 (-11%) at bar 50, then sawtooths.
    prices = [10.0] * 50 + _sawtooth(340, 8.90, 0.05)
    tape = flat_tape(prices=prices)
    attempts = {60: lambda api, tk, bar: api.enter(tk, "sell", 100, tag="late_short")}
    sim = DaySimulator({"TST": (tape, ctx_for(ssr_active=False))},
                       ScriptedStrategy(attempts), fill_cfg=CFG, seed=1)
    res = sim.run()
    assert res.ssr_triggered["TST"], "SSR flag must carry out of the day"
    entry_fills = [f for f in res.fills if f.side == "sell" and not f.is_exit]
    up = _upticks(prices)
    for f in entry_fills:
        idx = (f.ts.hour - 9) * 60 + f.ts.minute - 30
        assert idx in up, "post-trigger short filled on a non-uptick bar"


def test_ssr_fill_probability_half():
    """Across many seeds, an SSR market short pending over all-uptick bars
    should fill on the first bar ~50% of the time."""
    prices = [10.0 + 0.01 * i for i in range(390)]    # every bar an uptick
    tape = flat_tape(prices=prices)
    first = 0
    n = 200
    for s in range(n):
        strat = ScriptedStrategy({
            0: lambda api, tk, bar: api.enter(tk, "sell", 100, tag="s")})
        sim = DaySimulator({"TST": (tape, ctx_for(ssr_active=True))}, strat,
                           fill_cfg=CFG, seed=s)
        res = sim.run()
        fills = [f for f in res.fills if f.side == "sell" and not f.is_exit]
        assert fills, "with endless upticks the short must eventually fill"
        if fills[0].ts == tape["ts"][1]:
            first += 1
    assert 0.35 < first / n < 0.65, f"fill probability off 0.5: {first / n:.2f}"
