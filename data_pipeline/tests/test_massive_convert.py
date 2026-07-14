"""Massive flat-file csv.gz -> per-day parquet conversion, on a synthetic
fixture matching the documented schema (ticker, volume, open, close, high,
low, window_start ns-UTC, transactions)."""
import gzip
from datetime import datetime

import polars as pl
import pytest

import massive_downloader as md

NS = 10**9
# 2024-01-02 (EST): 09:30 ET = 14:30 UTC, 04:00 ET premarket = 09:00 UTC
T_0930 = 1704205800 * NS
T_0931 = T_0930 + 60 * NS
T_PM_0400 = T_0930 - 19800 * NS

HEADER = "ticker,volume,open,close,high,low,window_start,transactions"
ROWS = [
    # big-cap, always > $50 -> whole ticker dropped by price cap
    f"AAPL,1000000,190.1,190.5,190.9,189.8,{T_0930},5000",
    f"AAPL,900000,190.5,190.2,190.7,190.0,{T_0931},4500",
    # small-cap gapper, premarket bar included
    f"PHUN,50000,3.10,3.25,3.30,3.05,{T_PM_0400},150",
    f"PHUN,250000,3.25,3.60,3.70,3.20,{T_0930},900",
    # delisted-style ticker (must be KEPT)
    f"MULNQ,10000,0.51,0.49,0.52,0.48,{T_0930},60",
    # squeezer: crosses $50 intraday -> per-TICKER filter keeps BOTH bars
    f"SQZE,80000,48.0,49.9,50.5,47.5,{T_0930},400",
    f"SQZE,120000,50.0,61.0,62.0,49.5,{T_0931},700",
]


def _fixture_gz() -> bytes:
    return gzip.compress(("\n".join([HEADER] + ROWS) + "\n").encode())


def test_convert_schema_and_timestamps():
    bars = md.convert_minute_csv(_fixture_gz())
    assert bars.columns == ["ticker", "ts", "open", "high", "low", "close", "volume"]
    phun = bars.filter(pl.col("ticker") == "PHUN").sort("ts")
    # ns UTC -> ET naive wall time
    assert phun["ts"].to_list() == [datetime(2024, 1, 2, 4, 0),
                                    datetime(2024, 1, 2, 9, 30)]
    assert phun["open"].to_list() == [3.10, 3.25]
    assert phun["close"].to_list() == [3.25, 3.60]


def test_price_cap_is_per_ticker_not_per_row():
    bars = md.convert_minute_csv(_fixture_gz(), price_cap=50.0)
    tickers = set(bars["ticker"].unique().to_list())
    assert "AAPL" not in tickers               # never traded <= 50
    assert "MULNQ" in tickers                  # delisted-style kept
    # SQZE touched <=50 -> its FULL day kept, incl. the $61 bar
    sqze = bars.filter(pl.col("ticker") == "SQZE")
    assert sqze.height == 2
    assert sqze["close"].max() == 61.0


def test_no_price_cap_keeps_everything():
    bars = md.convert_minute_csv(_fixture_gz(), price_cap=None)
    assert set(bars["ticker"].unique().to_list()) == {"AAPL", "PHUN", "MULNQ", "SQZE"}


def test_write_day_parquet_roundtrip(tmp_path):
    bars = md.convert_minute_csv(_fixture_gz())
    out = tmp_path / "2024-01-02.parquet"
    md.write_day_parquet(bars, out)
    back = pl.read_parquet(out)
    assert back.height == bars.height
    assert back.schema["ts"] == pl.Datetime("us")


def test_schema_drift_detected():
    bad = gzip.compress(b"ticker,vol,o,c,h,l,start,n\nAAPL,1,1,1,1,1,1,1\n")
    with pytest.raises(ValueError, match="missing expected columns"):
        md.convert_minute_csv(bad)


def test_convert_day_csv():
    day_ns = 1704171600 * NS  # 2024-01-02 00:00 ET = 05:00 UTC
    raw = gzip.compress((HEADER + "\n"
                         f"PHUN,3000000,3.0,3.5,3.9,2.9,{day_ns},9000\n").encode())
    daily = md.convert_day_csv(raw)
    assert daily.columns == ["ticker", "date", "open", "high", "low", "close",
                             "volume", "transactions"]
    assert str(daily["date"][0]) == "2024-01-02"
    assert daily["close"][0] == 3.5


def test_flat_file_key_layout():
    from datetime import date
    assert (md.flat_file_key(md.MINUTE_PREFIX, date(2025, 11, 5))
            == "us_stocks_sip/minute_aggs_v1/2025/11/2025-11-05.csv.gz")
