"""Synthetic 1-minute tape generator: seeded random walks + scripted scenarios.

Every generator returns (bars: pl.DataFrame, ctx: DayContext) with bars
covering premarket 04:00 through 15:59 ET (scenarios may omit minutes to
script halts). Deterministic given `seed`.
"""
from __future__ import annotations

from datetime import date as Date, datetime, time, timedelta

import numpy as np
import polars as pl

from schema import DayContext, context_from_bars, normalize_bars

MINUTES_PM = 330   # 04:00-09:29
MINUTES_RTH = 390  # 09:30-15:59


def _minutes(d: Date) -> list[datetime]:
    start = datetime.combine(d, time(4, 0))
    return [start + timedelta(minutes=i) for i in range(MINUTES_PM + MINUTES_RTH)]


def _u_shaped_volume(n_pm: int, n_rth: int, base: float, rng) -> np.ndarray:
    """Premarket ramps into the open; RTH volume is U-shaped (open/close heavy)."""
    pm = base * 0.05 * np.linspace(0.2, 3.0, n_pm) ** 2
    x = np.linspace(-1.0, 1.0, n_rth)
    rth = base * (0.3 + 2.2 * x ** 4 + 1.5 * np.exp(-((x + 1) * 8) ** 2))
    v = np.concatenate([pm, rth])
    v *= rng.lognormal(0.0, 0.35, v.size)
    return np.maximum(v, 1.0).round()


def _bars_from_path(ticker: str, ts: list[datetime], px: np.ndarray,
                    vol: np.ndarray, rng, intrabar_vol: float = 0.002) -> pl.DataFrame:
    """Turn a per-minute price path (closes) into OHLC bars."""
    n = len(ts)
    close = px
    open_ = np.concatenate([[px[0]], px[:-1]])
    span = np.abs(close - open_) + close * intrabar_vol * rng.random(n)
    high = np.maximum(open_, close) + 0.3 * span * rng.random(n)
    low = np.minimum(open_, close) - 0.3 * span * rng.random(n)
    low = np.maximum(low, 0.05)
    return normalize_bars(pl.DataFrame({
        "ticker": [ticker] * n, "ts": ts, "open": open_, "high": high,
        "low": low, "close": close, "volume": vol,
    }))


def random_walk_day(ticker: str = "RWK", d: Date = Date(2024, 1, 2), *,
                    seed: int = 0, prev_close: float = 5.0,
                    minute_vol: float = 0.004, drift: float = 0.0,
                    base_volume: float = 20_000.0) -> tuple[pl.DataFrame, DayContext]:
    """Zero-edge (by default) geometric random walk with U-shaped volume."""
    rng = np.random.default_rng(seed)
    ts = _minutes(d)
    n = len(ts)
    rets = rng.normal(drift, minute_vol, n)
    px = prev_close * np.exp(np.cumsum(rets))
    vol = _u_shaped_volume(MINUTES_PM, MINUTES_RTH, base_volume, rng)
    bars = _bars_from_path(ticker, ts, px, vol, rng)
    return bars, context_from_bars(bars, ticker, prev_close)


def _scenario(ticker: str, d: Date, seed: int, prev_close: float,
              segments: list[tuple[int, float, float]], base_volume: float,
              drop_windows: list[tuple[int, int]] | None = None,
              ssr_active: bool = False) -> tuple[pl.DataFrame, DayContext]:
    """Piecewise-drift path. segments: (n_minutes, total_log_return, noise_vol).
    drop_windows: (start_idx, n_minutes) bar ranges removed => tape gaps (halts)."""
    rng = np.random.default_rng(seed)
    ts = _minutes(d)
    rets: list[np.ndarray] = []
    for n, tot, nv in segments:
        rets.append(rng.normal(tot / n, nv, n))
    r = np.concatenate(rets)[: len(ts)]
    if r.size < len(ts):
        r = np.concatenate([r, rng.normal(0, 0.002, len(ts) - r.size)])
    px = prev_close * np.exp(np.cumsum(r))
    vol = _u_shaped_volume(MINUTES_PM, MINUTES_RTH, base_volume, rng)
    bars = _bars_from_path(ticker, ts, px, vol, rng)
    if drop_windows:
        keep = np.ones(len(ts), dtype=bool)
        for start, n in drop_windows:
            keep[start:start + n] = False
        bars = bars.filter(pl.Series(keep))
    ctx = context_from_bars(bars, ticker, prev_close, ssr_active=ssr_active)
    return bars, ctx


def gap_up_fade_day(ticker: str = "FADE", d: Date = Date(2024, 1, 3), *,
                    seed: int = 1, prev_close: float = 4.0) -> tuple[pl.DataFrame, DayContext]:
    """Gaps +60% premarket, spikes into the open, fades to below open by close."""
    return _scenario(ticker, d, seed, prev_close, base_volume=60_000, segments=[
        (MINUTES_PM, 0.55, 0.004),   # premarket ramp to ~+73%
        (30, 0.08, 0.006),           # opening push
        (MINUTES_RTH - 30, -0.45, 0.004),  # all-day fade
    ])


def gap_and_go_day(ticker: str = "SQZE", d: Date = Date(2024, 1, 4), *,
                   seed: int = 2, prev_close: float = 3.0) -> tuple[pl.DataFrame, DayContext]:
    """Gaps up premarket and squeezes higher through the morning, holds gains."""
    return _scenario(ticker, d, seed, prev_close, base_volume=80_000, segments=[
        (MINUTES_PM, 0.35, 0.004),
        (90, 0.50, 0.007),           # morning squeeze
        (MINUTES_RTH - 90, 0.02, 0.004),
    ])


def halt_chain_day(ticker: str = "HALT", d: Date = Date(2024, 1, 5), *,
                   seed: int = 3, prev_close: float = 3.0) -> tuple[pl.DataFrame, DayContext]:
    """Squeeze with two limit-up halts (>=5-min tape gaps) then a collapse:
    second reopen gaps DOWN hard — traps longs through the halt."""
    up1_end = MINUTES_PM + 25            # halt 1 after 25 min of RTH squeeze
    reopen1 = up1_end + 6                # 6-minute gap
    up2_end = reopen1 + 15               # runs again, halts again
    reopen2 = up2_end + 8                # 8-minute gap, reopens DOWN
    segs = [
        (MINUTES_PM, 0.30, 0.004),
        (25, 0.35, 0.008),               # squeeze into halt 1
        (6, 0.10, 0.002),                # (dropped) inside halt 1
        (15, 0.25, 0.008),               # squeeze into halt 2
        (8, -0.45, 0.002),               # (dropped) collapse happens inside halt 2
        (MINUTES_RTH - 54, -0.15, 0.005),
    ]
    return _scenario(ticker, d, seed, prev_close, segments=segs, base_volume=100_000,
                     drop_windows=[(up1_end, 6), (up2_end, 8)])


def ssr_trigger_day(ticker: str = "SSRD", d: Date = Date(2024, 1, 8), *,
                    seed: int = 4, prev_close: float = 8.0,
                    pre_triggered: bool = False) -> tuple[pl.DataFrame, DayContext]:
    """Falls >10% below prev_close intraday -> SSR triggers mid-day; choppy after.
    pre_triggered=True marks SSR active from the open (day-2 style)."""
    return _scenario(ticker, d, seed, prev_close, base_volume=40_000, segments=[
        (MINUTES_PM, -0.02, 0.003),
        (60, -0.15, 0.004),              # -10% breach during RTH
        (MINUTES_RTH - 60, 0.0, 0.005),  # choppy (upticks + downticks) after
    ], ssr_active=pre_triggered)
