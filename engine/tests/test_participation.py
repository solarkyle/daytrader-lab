"""GATE H: participation caps — fills never exceed 5% of bar volume; position
size never exceeds 1% of premarket volume."""
from __future__ import annotations

from fills import FillConfig
from sim import DaySimulator
from helpers import ScriptedStrategy, ctx_for, flat_tape

CFG = FillConfig(locate_available_prob=1.0)


def test_entry_capped_at_5pct_bar_volume():
    tape = flat_tape(volume=1_000)               # 5% cap = 50 shares
    strat = ScriptedStrategy({
        1: lambda api, tk, bar: api.enter(tk, "buy", 10_000, tag="big"),
    })
    sim = DaySimulator({"TST": (tape, ctx_for(pm_volume=50_000_000))}, strat,
                       fill_cfg=CFG)
    res = sim.run()
    entries = [f for f in res.fills if not f.is_exit]
    assert len(entries) == 1
    assert entries[0].qty == 50, "fill must be capped at 5% of bar volume"
    assert any("remainder cancelled" in line for line in res.log)
    # entry order must be dead: no further entry fills the rest of the day
    assert sum(f.qty for f in res.fills if not f.is_exit) == 50


def test_exit_remainder_keeps_working():
    # exits are not cancelled on partial: EOD flat clears what remains.
    tape = flat_tape(volume=1_000)
    strat = ScriptedStrategy({
        1: lambda api, tk, bar: api.enter(tk, "buy", 50, tag="in"),
        5: lambda api, tk, bar: api.exit_market(tk, tag="out"),
    })
    sim = DaySimulator({"TST": (tape, ctx_for())}, strat, fill_cfg=CFG)
    res = sim.run()
    assert sum(f.qty for f in res.fills if f.is_exit) == 50
    assert sim.positions["TST"].qty == 0


def test_position_capped_at_1pct_premarket_volume():
    tape = flat_tape(volume=1_000_000)
    strat = ScriptedStrategy({
        1: lambda api, tk, bar: api.enter(tk, "buy", 10_000, tag="big"),
    })
    ctx = ctx_for(pm_volume=50_000)              # 1% cap = 500 shares
    sim = DaySimulator({"TST": (tape, ctx)}, strat, fill_cfg=CFG)
    res = sim.run()
    entries = [f for f in res.fills if not f.is_exit]
    assert len(entries) == 1
    assert entries[0].qty == 500, "position must be capped at 1% of PM volume"
    assert any("1% PM volume" in line for line in res.log)
