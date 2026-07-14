"""Kill switch (-2R stops the day) and parameter-jitter helper."""
from __future__ import annotations

from fills import FillConfig
from metrics import jitter_params
from risk import RiskConfig
from sim import DaySimulator
from helpers import ScriptedStrategy, ctx_for, flat_tape

CFG = FillConfig(locate_available_prob=1.0)


def test_kill_switch_blocks_new_entries():
    # one ~-325 loss on R=$100 trips the -2R (=-$200) kill switch.
    prices = [10.0] * 10 + [9.5] * 380
    tape = flat_tape(prices=prices)
    strat = ScriptedStrategy({
        1: lambda api, tk, bar: api.enter(tk, "buy", 500, tag="loser"),
        12: lambda api, tk, bar: api.exit_market(tk, tag="bail"),
        30: lambda api, tk, bar: api.enter(tk, "buy", 500, tag="blocked"),
    })
    sim = DaySimulator({"TST": (tape, ctx_for())}, strat, fill_cfg=CFG,
                       risk_cfg=RiskConfig(risk_per_trade=100.0))
    res = sim.run()
    assert res.killed
    assert len(res.trades) == 1 and res.trades[0].net < -200
    entries = [f for f in res.fills if not f.is_exit]
    assert len(entries) == 1, "post-kill entry must be blocked"
    assert any("KILL SWITCH" in line for line in sim.risk.log)
    assert any("entry blocked" in line for line in res.log)


def test_jitter_params_reports_edge_survival():
    run_fn = lambda p: {"net_pnl": 100.0 - abs(p["x"] - 10.0) * 20}
    out = jitter_params(run_fn, {"x": 10.0}, ["x"], pct=0.20)
    assert set(out["net_by_variant"]) == {"base", "x-20%", "x+20%"}
    assert out["net_by_variant"]["base"] == 100.0
    assert out["net_by_variant"]["x+20%"] == 60.0
    assert out["edge_survives"] is True
    out2 = jitter_params(run_fn, {"x": 14.0}, ["x"], pct=0.20)
    assert out2["edge_survives"] is False       # x+20% => net < 0
