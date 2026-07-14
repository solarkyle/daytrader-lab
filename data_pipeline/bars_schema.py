"""Shared canonical 1-minute bar schema for ALL data sources.

Downstream (universe builder, engine/) is source-agnostic: whether bars came
from Massive flat files or Alpaca REST, every per-day parquet at
data_pipeline/out/bars/{YYYY-MM-DD}.parquet has exactly these columns:

    ticker  Utf8
    ts      Datetime(us)  -- America/New_York WALL time, timezone-naive
    open    Float64
    high    Float64
    low     Float64
    close   Float64
    volume  Float64

This mirrors engine/schema.py::BAR_SCHEMA minus the optional `halted` column
(engine.schema.normalize_bars adds halted=False when the column is absent).
A unit test (tests/test_bars_schema.py) asserts the two stay in sync.
"""
from __future__ import annotations

from pathlib import Path

import polars as pl

ET_ZONE = "America/New_York"

BAR_COLUMNS = ["ticker", "ts", "open", "high", "low", "close", "volume"]

BAR_SCHEMA: dict[str, pl.DataType] = {
    "ticker": pl.Utf8,
    "ts": pl.Datetime("us"),
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "volume": pl.Float64,
}


def et_naive_from_epoch_ns(expr: pl.Expr) -> pl.Expr:
    """Unix-epoch nanosecond integer (UTC) -> ET wall time, tz-naive, us unit.

    Used for Massive/Polygon flat-file `window_start`.
    """
    return (
        expr.cast(pl.Int64)
        .cast(pl.Datetime("ns"))            # naive, but epoch == UTC
        .dt.replace_time_zone("UTC")
        .dt.convert_time_zone(ET_ZONE)
        .dt.replace_time_zone(None)
        .dt.cast_time_unit("us")
    )


def et_naive_from_utc_string(expr: pl.Expr) -> pl.Expr:
    """RFC-3339 UTC string (e.g. '2024-01-02T14:30:00Z') -> ET naive, us unit.

    Used for Alpaca REST bar/news timestamps.
    """
    return (
        expr.str.to_datetime(time_unit="us", time_zone="UTC", strict=False)
        .dt.convert_time_zone(ET_ZONE)
        .dt.replace_time_zone(None)
    )


def finalize_bars(df: pl.DataFrame) -> pl.DataFrame:
    """Coerce a raw frame (already having BAR_COLUMNS) to the canonical
    schema: select/cast, drop null rows, dedupe (ticker, ts), sort."""
    df = df.select(
        pl.col("ticker").cast(pl.Utf8),
        pl.col("ts").cast(pl.Datetime("us")),
        *[pl.col(c).cast(pl.Float64) for c in ("open", "high", "low", "close", "volume")],
    )
    df = df.drop_nulls(["ticker", "ts", "open", "high", "low", "close"])
    df = df.unique(subset=["ticker", "ts"], keep="first")
    return df.sort(["ticker", "ts"])


def empty_bars() -> pl.DataFrame:
    return pl.DataFrame(schema=BAR_SCHEMA)


def write_day_parquet(df: pl.DataFrame, out_path: Path | str) -> Path:
    """Finalize + write a per-day bars parquet, then read it back and verify
    it is non-empty and canonical (defensive: never leave a corrupt file
    looking 'done', because resume logic skips existing files)."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df = finalize_bars(df)
    if df.is_empty():
        raise ValueError(f"refusing to write empty bars parquet: {out_path}")
    tmp = out_path.with_suffix(".parquet.tmp")
    df.write_parquet(tmp)
    back = pl.read_parquet(tmp)
    if back.is_empty() or back.columns != BAR_COLUMNS:
        raise IOError(f"read-back verification failed for {tmp}")
    tmp.replace(out_path)
    return out_path
