"""Alpaca REST response -> parquet mapping, on canned JSON fixtures matching
the documented /v2/stocks/bars and /v1beta1/news payload shapes."""
from datetime import datetime

import polars as pl

import alpaca_downloader as ad
import bars_schema as bs

BARS_PAYLOAD = {
    "bars": {
        "GME": [
            # premarket bar (09:00 UTC = 04:00 ET on EST date)
            {"t": "2024-01-02T09:00:00Z", "o": 17.5, "h": 17.8, "l": 17.4,
             "c": 17.7, "v": 12000, "n": 55, "vw": 17.6},
            {"t": "2024-01-02T14:30:00Z", "o": 17.9, "h": 18.2, "l": 17.8,
             "c": 18.0, "v": 500000, "n": 2100, "vw": 18.0},
        ],
        "PHUN": [
            {"t": "2024-07-02T13:30:00Z", "o": 3.1, "h": 3.3, "l": 3.0,
             "c": 3.2, "v": 40000, "n": 210, "vw": 3.15},
        ],
        "EMPTY": [],
    },
    "next_page_token": "abc123",
}

NEWS_PAYLOAD = {
    "news": [
        {"id": 101, "headline": "PHUN announces offering",
         "created_at": "2024-01-02T13:05:00Z", "source": "benzinga",
         "symbols": ["PHUN", "GME"], "url": "https://example.com/a",
         "author": "x", "summary": "..."},
        {"id": 102, "headline": "No-symbol macro item",
         "created_at": "2024-01-02T14:00:00Z", "source": "benzinga",
         "symbols": [], "url": "https://example.com/b"},
    ],
    "next_page_token": None,
}


def test_bars_mapping_schema_and_tz():
    df = ad.bars_json_to_frame(BARS_PAYLOAD)
    assert df.schema == pl.Schema(bs.BAR_SCHEMA)
    assert df.height == 3                       # EMPTY symbol contributes 0
    gme = df.filter(pl.col("ticker") == "GME").sort("ts")
    # UTC -> ET naive, winter (EST) and the vw/n extras dropped
    assert gme["ts"].to_list() == [datetime(2024, 1, 2, 4, 0),
                                   datetime(2024, 1, 2, 9, 30)]
    phun = df.filter(pl.col("ticker") == "PHUN")
    assert phun["ts"][0] == datetime(2024, 7, 2, 9, 30)   # EDT
    assert phun["volume"][0] == 40000.0


def test_bars_mapping_empty_payload():
    df = ad.bars_json_to_frame({"bars": {}, "next_page_token": None})
    assert df.is_empty() and df.schema == pl.Schema(bs.BAR_SCHEMA)


def test_bars_same_shape_as_massive_output():
    """Source-agnostic guarantee: identical columns + dtypes to the Massive
    converter output."""
    import gzip
    import massive_downloader as md
    fx = gzip.compress((
        "ticker,volume,open,close,high,low,window_start,transactions\n"
        f"PHUN,1,3.0,3.1,3.2,2.9,{1704205800*10**9},5\n").encode())
    m = md.convert_minute_csv(fx)
    a = ad.bars_json_to_frame(BARS_PAYLOAD)
    assert m.schema == a.schema


def test_news_mapping():
    df = ad.news_json_to_frame(NEWS_PAYLOAD)
    assert df.columns == ["ts", "ticker", "headline", "source", "article_id", "url"]
    # article 101 expands to one row per symbol
    a101 = df.filter(pl.col("article_id") == 101)
    assert sorted(a101["ticker"].to_list()) == ["GME", "PHUN"]
    assert a101["ts"][0] == datetime(2024, 1, 2, 8, 5)    # 13:05 UTC -> 08:05 EST
    assert a101["source"][0] == "benzinga"
    # symbol-less article kept with null ticker (macro news)
    a102 = df.filter(pl.col("article_id") == 102)
    assert a102.height == 1 and a102["ticker"][0] is None


def test_news_mapping_empty():
    df = ad.news_json_to_frame({"news": [], "next_page_token": None})
    assert df.is_empty() and list(df.schema) == list(ad.NEWS_SCHEMA)
