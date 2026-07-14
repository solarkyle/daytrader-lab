"""Per-strategy performance report: headline stats, regime splits,
parameter-jitter edge-survival helper. Input is the trades frame produced by
runner (one row per closed trade; columns as in sim.Trade)."""
from __future__ import annotations

from datetime import date as Date
from typing import Callable, Iterable

import numpy as np
import polars as pl

TRADE_COLUMNS = ["ticker", "date", "side", "qty", "entry_ts", "entry_px",
                 "exit_ts", "exit_px", "gross", "gross_ref", "fees", "net",
                 "entry_tag", "exit_tag"]


def trades_to_frame(trades: Iterable) -> pl.DataFrame:
    rows = [{c: getattr(t, c) for c in TRADE_COLUMNS} for t in trades]
    if not rows:
        return pl.DataFrame(schema={c: pl.Object for c in TRADE_COLUMNS})
    return pl.DataFrame(rows)


def daily_pnl(trades: pl.DataFrame) -> pl.DataFrame:
    return (trades.group_by("date").agg(pl.col("net").sum(), pl.col("gross").sum())
            .sort("date"))


def compute_metrics(trades: pl.DataFrame, n_days: int | None = None) -> dict:
    """Headline stats. n_days: total session count incl. flat days (for Sharpe)."""
    if trades.height == 0:
        return {"n_trades": 0, "gross_pnl": 0.0, "net_pnl": 0.0}
    net = trades["net"].to_numpy()
    days = daily_pnl(trades)
    dnet = days["net"].to_numpy().astype(float)
    if n_days and n_days > days.height:              # pad flat days
        dnet = np.concatenate([dnet, np.zeros(n_days - days.height)])
    sharpe = float(dnet.mean() / dnet.std(ddof=1) * np.sqrt(252)) \
        if dnet.size > 1 and dnet.std(ddof=1) > 0 else float("nan")
    eq = np.cumsum(dnet)
    max_dd = float((np.maximum.accumulate(eq) - eq).max()) if eq.size else 0.0
    wins, losses = net[net > 0], net[net < 0]
    pf = float(wins.sum() / -losses.sum()) if losses.size and losses.sum() < 0 \
        else float("inf") if wins.size else float("nan")
    t_stat = float(net.mean() / (net.std(ddof=1) / np.sqrt(net.size))) \
        if net.size > 1 and net.std(ddof=1) > 0 else float("nan")
    total_net = float(net.sum())
    top5 = np.sort(dnet)[-5:]
    top5_conc = float(top5.sum() / total_net * 100) if total_net > 0 else float("nan")
    return {
        "n_trades": int(trades.height),
        "n_days": int(n_days or days.height),
        "gross_pnl": float(trades["gross"].sum()),
        "net_pnl": total_net,
        "total_fees": float(trades["fees"].sum()),
        "sharpe_daily_ann": sharpe,
        "profit_factor": pf,
        "max_drawdown": max_dd,
        "win_rate": float((net > 0).mean()),
        "t_stat": t_stat,
        "avg_trade_net": float(net.mean()),
        "top5_day_pnl_pct": top5_conc,
    }


def regime_split(trades: pl.DataFrame,
                 splits: dict[str, tuple[Date, Date]]) -> dict[str, dict]:
    """Caller passes named (start, end) date ranges (inclusive)."""
    out = {}
    for name, (start, end) in splits.items():
        sub = trades.filter((pl.col("date") >= start) & (pl.col("date") <= end))
        out[name] = compute_metrics(sub)
    return out


def jitter_params(run_fn: Callable[[dict], dict], base_params: dict,
                  names: list[str], pct: float = 0.20) -> dict:
    """Rerun `run_fn(params) -> metrics` with each named param at +/-pct.
    Reports net P&L per variant and whether the edge survives (net > 0 in
    every variant, given base net > 0)."""
    base = run_fn(dict(base_params))
    rows = {"base": base}
    for name in names:
        for direction in (-1, +1):
            p = dict(base_params)
            p[name] = p[name] * (1 + direction * pct)
            rows[f"{name}{'+' if direction > 0 else '-'}{int(pct * 100)}%"] = run_fn(p)
    nets = {k: v.get("net_pnl", 0.0) for k, v in rows.items()}
    survives = base.get("net_pnl", 0.0) > 0 and all(v > 0 for v in nets.values())
    return {"variants": rows, "net_by_variant": nets, "edge_survives": survives}


def format_report(name: str, m: dict, regimes: dict[str, dict] | None = None,
                  extra_lines: list[str] | None = None) -> str:
    """Render REPORT.md content."""
    def fmt(v):
        return f"{v:,.2f}" if isinstance(v, float) else str(v)
    lines = [f"# Backtest Report — {name}", ""]
    lines += ["| metric | value |", "|---|---|"]
    lines += [f"| {k} | {fmt(v)} |" for k, v in m.items()]
    if regimes:
        lines += ["", "## Regime splits", "",
                  "| regime | trades | gross | net | sharpe | win rate |", "|---|---|---|---|---|---|"]
        for rname, rm in regimes.items():
            lines.append(
                f"| {rname} | {rm.get('n_trades', 0)} | {fmt(rm.get('gross_pnl', 0.0))} "
                f"| {fmt(rm.get('net_pnl', 0.0))} | {fmt(rm.get('sharpe_daily_ann', float('nan')))} "
                f"| {fmt(rm.get('win_rate', float('nan')))} |")
    if extra_lines:
        lines += [""] + extra_lines
    lines.append("")
    return "\n".join(lines)
