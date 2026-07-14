"""Canonical per-day 1-minute bar schema + DayContext.

All timestamps are ET, timezone-naive. Sessions: premarket 04:00-09:29,
RTH 09:30-15:59 (bar stamped 15:59 covers through 16:00).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as Date, datetime, time

import polars as pl

# Canonical bar columns. `halted` is optional in input files (assumed False
# when absent); it marks bars printed while the stock is explicitly halted.
BAR_SCHEMA: dict[str, pl.DataType] = {
    "ticker": pl.Utf8,
    "ts": pl.Datetime("us"),
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Float64,
    "halted": pl.Boolean,
}

PREMARKET_OPEN = time(4, 0)
RTH_OPEN = time(9, 30)
RTH_CLOSE = time(16, 0)


def normalize_bars(df: pl.DataFrame) -> pl.DataFrame:
    """Coerce a raw bar frame to the canonical schema, add session flags,
    and sort by (ticker, ts). Idempotent."""
    if "halted" not in df.columns:
        df = df.with_columns(pl.lit(False).alias("halted"))
    df = df.select(
        pl.col("ticker").cast(pl.Utf8),
        pl.col("ts").cast(pl.Datetime("us")),
        *[pl.col(c).cast(pl.Float64) for c in ("open", "high", "low", "close", "volume")],
        pl.col("halted").cast(pl.Boolean),
    )
    t = pl.col("ts").dt.time()
    df = df.with_columns(
        ((t >= PREMARKET_OPEN) & (t < RTH_OPEN)).alias("premarket"),
        ((t >= RTH_OPEN) & (t < RTH_CLOSE)).alias("rth"),
    )
    return df.sort(["ticker", "ts"])


def is_rth(ts: datetime) -> bool:
    return RTH_OPEN <= ts.time() < RTH_CLOSE


def is_premarket(ts: datetime) -> bool:
    return PREMARKET_OPEN <= ts.time() < RTH_OPEN


@dataclass
class DayContext:
    """Per-(ticker, day) context available to strategies at premarket end."""
    ticker: str
    date: Date
    prev_close: float
    pm_high: float = 0.0
    pm_low: float = 0.0
    pm_volume: float = 0.0
    pm_dollar_volume: float = 0.0
    float_shares: float | None = None
    catalyst: bool = False
    ssr_active: bool = False          # SSR carried in from a prior -10% day
    extras: dict = field(default_factory=dict)

    @property
    def gap_pct(self) -> float:
        """Premarket-high gap vs prev close (rough gap magnitude signal)."""
        if self.prev_close <= 0:
            return 0.0
        return self.pm_high / self.prev_close - 1.0


def context_from_bars(df: pl.DataFrame, ticker: str, prev_close: float,
                      **kwargs) -> DayContext:
    """Build a DayContext by computing premarket stats from a day's bars."""
    day = df.filter(pl.col("ticker") == ticker)
    d = day["ts"][0].date()
    pm = day.filter(pl.col("premarket"))
    ctx = DayContext(ticker=ticker, date=d, prev_close=prev_close, **kwargs)
    if pm.height:
        ctx.pm_high = float(pm["high"].max())
        ctx.pm_low = float(pm["low"].min())
        ctx.pm_volume = float(pm["volume"].sum())
        ctx.pm_dollar_volume = float((pm["close"] * pm["volume"]).sum())
    return ctx
