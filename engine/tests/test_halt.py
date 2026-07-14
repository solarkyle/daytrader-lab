"""GATE H: halt handling — a long trapped through a halt cannot exit during
the halt; its stop fills at the reopen bar's open, gapping through the stop."""
from __future__ import annotations

import pytest

from fills import FillConfig
from sim import DaySimulator
from synthetic import halt_chain_day
from helpers import ScriptedStrategy, ctx_for, flat_tape

CFG = FillConfig(locate_available_prob=1.0)


def _stop_after_entry(stop_frac):
    def act(api, ticker, bar):
        if api.position(ticker) > 0:
            api.exit_stop(ticker, api.entry_price(ticker) * stop_frac, tag="stop")
    return act


def test_stop_gaps_through_tape_halt():
    # price 5.00; long entered at bar 3; halt: bars 10..18 missing (8 min gap);
    # reopen bar 19 opens at 3.00, far below the ~4.90 stop.
    prices = [5.0] * 10 + [3.0] * 380
    tape = flat_tape(prices=prices, skip_idx=set(range(10, 19)))
    strat = ScriptedStrategy({
        2: lambda api, tk, bar: api.enter(tk, "buy", 100, tag="long"),
        3: _stop_after_entry(0.98),
    })
    sim = DaySimulator({"TST": (tape, ctx_for())}, strat, fill_cfg=CFG)
    res = sim.run()

    stop_trades = [t for t in res.trades if t.exit_tag == "stop"]
    assert len(stop_trades) == 1
    t = stop_trades[0]
    stop_trigger = t.entry_px * 0.98
    reopen_ts = tape["ts"][10]                    # first bar after the gap (09:49)
    assert t.exit_ts == reopen_ts, "stop must fill at the reopen bar, not inside the gap"
    # fill is at reopen OPEN (3.00) minus post-halt spread and 2% stop slippage
    expected = 3.0 * (1 - CFG.half_spread_frac(3.0, CFG.post_halt_spread_mult) - CFG.stop_slip)
    assert t.exit_px == pytest.approx(expected)
    assert t.exit_px < stop_trigger * 0.9, "loss must gap far beyond the stop"


def test_no_exit_during_explicit_halt_flag():
    # bars 5..11 flagged halted while price sits below the stop; the stop may
    # only fill on bar 12, the first unhalted bar.
    prices = [5.0] * 5 + [4.0] * 385
    tape = flat_tape(prices=prices, halted_idx=set(range(5, 12)))
    strat = ScriptedStrategy({
        1: lambda api, tk, bar: api.enter(tk, "buy", 100, tag="long"),
        2: _stop_after_entry(0.98),
    })
    sim = DaySimulator({"TST": (tape, ctx_for())}, strat, fill_cfg=CFG)
    res = sim.run()
    stop_trades = [t for t in res.trades if t.exit_tag == "stop"]
    assert len(stop_trades) == 1
    assert stop_trades[0].exit_ts.minute == 42, "must fill on first unhalted bar (09:42)"


def test_halt_chain_scenario_detects_halts():
    bars, ctx = halt_chain_day()
    sim = DaySimulator({ctx.ticker: (bars, ctx)},
                       ScriptedStrategy({}), fill_cfg=CFG)
    reopens = [b for s in sim._streams for b in s if b.reopen]
    assert len(reopens) == 2, "halt-chain tape must produce two reopen bars"
    assert all(b.post_halt for b in reopens)
