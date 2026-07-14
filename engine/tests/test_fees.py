"""GATE H: fee test — hand-computed expected costs on a scripted 2-trade day
match the engine to the cent.

Tape: constant 10.00, RTH only, huge volume. Band for $10.00 is 30 bps full
spread => half-spread 0.0015. All trades outside the first 15 minutes, no
halts => spread multiplier 1. Adverse slip 0.5%, commission $0.005/sh,
locate fee 1% of short entry notional.

Trade 1 (long 100):
  entry  ref 10.00 -> px 10 * (1 + 0.0015 + 0.005) = 10.0650 ; comm 0.50
  exit   ref 10.00 -> px 10 * (1 - 0.0015 - 0.005) =  9.9350 ; comm 0.50
  gross = (9.9350 - 10.0650) * 100 = -13.00 ; fees 1.00 ; net -14.00
Trade 2 (short 200, covered by forced EOD flat):
  entry  ref 10.00 -> px 9.9350 ; comm 1.00 ; locate 1% * 9.935 * 200 = 19.87
  eod    ref 10.00 -> px 10.0650 ; comm 1.00
  gross = (9.9350 - 10.0650) * 200 = -26.00 ; fees 21.87 ; net -47.87
Day totals: gross -39.00, fees 22.87, net -61.87.
"""
from __future__ import annotations

import pytest

from fills import FillConfig
from sim import DaySimulator
from helpers import ScriptedStrategy, ctx_for, flat_tape

CFG = FillConfig(locate_available_prob=1.0)
CENT = 0.005


def test_two_trade_day_costs_to_the_cent():
    tape = flat_tape(price=10.0, volume=1_000_000)
    strat = ScriptedStrategy({
        40: lambda api, tk, bar: api.enter(tk, "buy", 100, tag="t1"),
        80: lambda api, tk, bar: api.exit_market(tk, tag="t1_out"),
        120: lambda api, tk, bar: api.enter(tk, "sell", 200, tag="t2"),
    })
    sim = DaySimulator({"TST": (tape, ctx_for())}, strat, fill_cfg=CFG, seed=0)
    res = sim.run()
    assert len(res.trades) == 2

    t1 = next(t for t in res.trades if t.entry_tag == "t1")
    assert t1.side == "long" and t1.qty == 100
    assert t1.entry_px == pytest.approx(10.0650, abs=CENT)
    assert t1.exit_px == pytest.approx(9.9350, abs=CENT)
    assert t1.gross == pytest.approx(-13.00, abs=CENT)
    assert t1.fees == pytest.approx(1.00, abs=CENT)
    assert t1.net == pytest.approx(-14.00, abs=CENT)

    t2 = next(t for t in res.trades if t.entry_tag == "t2")
    assert t2.side == "short" and t2.qty == 200
    assert t2.exit_tag == "eod_flat"
    assert t2.entry_px == pytest.approx(9.9350, abs=CENT)
    assert t2.exit_px == pytest.approx(10.0650, abs=CENT)
    assert t2.gross == pytest.approx(-26.00, abs=CENT)
    assert t2.fees == pytest.approx(21.87, abs=CENT)
    assert t2.net == pytest.approx(-47.87, abs=CENT)

    assert sum(t.gross for t in res.trades) == pytest.approx(-39.00, abs=CENT)
    assert sum(t.fees for t in res.trades) == pytest.approx(22.87, abs=CENT)
    assert sum(t.net for t in res.trades) == pytest.approx(-61.87, abs=CENT)
