"""Alpaca historical downloader -- SKELETON until keys arrive ($0 fallback).

Bars: GET {data_base}/v2/stocks/bars
      feed=sip, adjustment=raw, timeframe=1Min, paginated via next_page_token.
      SIP history back to 2016 works on the FREE data plan as long as the
      query `end` is >= 15 minutes old. Premarket/postmarket bars are included
      by default for minute timeframes (we keep everything; the engine's
      session flags handle 04:00-16:00 ET).
News: GET {data_base}/v1beta1/news  (Benzinga-powered, back to ~2015, free)
      -> out/news.parquet (ts, ticker, headline, source; one row per
      article x symbol, plus article id/url for dedupe & later NLP).

Auth headers: APCA-API-KEY-ID / APCA-API-SECRET-KEY from config.toml [alpaca].

Output bars use the SAME canonical per-day parquet as massive_downloader
(bars_schema.py): out/bars/{date}.parquet -- ticker, ts (ET naive), open,
high, low, close, volume. Downstream is source-agnostic.

Caveat (research/04): Alpaca delisted-ticker coverage is spotty ->
survivorship risk for reverse-split-to-zero gappers. Prefer Massive flat
files when those keys exist; use this to fill gaps / for news.

Usage:
    python data_pipeline/alpaca_downloader.py check-config
    python data_pipeline/alpaca_downloader.py bars --symbols AAPL,GME --start 2024-01-02 --end 2024-01-05
    python data_pipeline/alpaca_downloader.py bars --symbols-file symbols.txt --start ... --end ...
    python data_pipeline/alpaca_downloader.py news --start 2015-01-01 --end 2026-07-12 [--symbols AAPL,GME]
Resume: bar dates whose out/bars/{date}.parquet already exists are skipped
(unless --merge, which unions new symbols into existing day files).
"""
from __future__ import annotations

import argparse
import sys
import time
import tomllib
from datetime import date as Date, timedelta
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from bars_schema import (BAR_SCHEMA, et_naive_from_utc_string,  # noqa: E402
                         finalize_bars, write_day_parquet)

CONFIG_PATH = HERE / "config.toml"
BARS_DIR = HERE / "out" / "bars"
NEWS_PARQUET = HERE / "out" / "news.parquet"

DEFAULT_DATA_BASE = "https://data.alpaca.markets"
BAR_LIMIT = 10000        # max rows per page
NEWS_LIMIT = 50          # news API max page size
SYMBOL_BATCH = 100       # symbols per bars request (keep URLs sane)
REQ_SLEEP = 0.35         # ~170 req/min, under the free 200/min cap

NEWS_SCHEMA = {
    "ts": pl.Datetime("us"),     # ET naive (created_at converted)
    "ticker": pl.Utf8,
    "headline": pl.Utf8,
    "source": pl.Utf8,
    "article_id": pl.Int64,
    "url": pl.Utf8,
}


# -------------------------------------------------------------------- config

def load_config() -> dict:
    if not CONFIG_PATH.exists():
        raise SystemExit(
            f"missing {CONFIG_PATH}\n"
            "copy config.example.toml -> config.toml and fill in [alpaca] keys"
        )
    with CONFIG_PATH.open("rb") as f:
        cfg = tomllib.load(f)
    a = cfg.get("alpaca", {})
    a.setdefault("data_base", DEFAULT_DATA_BASE)
    a.setdefault("feed", "sip")
    return a


def have_keys(a: dict) -> bool:
    return bool(a.get("key_id")) and bool(a.get("secret_key"))


def _session(a: dict):
    import requests
    s = requests.Session()
    s.headers.update({
        "APCA-API-KEY-ID": a["key_id"],
        "APCA-API-SECRET-KEY": a["secret_key"],
        "Accept": "application/json",
    })
    return s


def _get_json(sess, url: str, params: dict, retries: int = 4) -> dict:
    for attempt in range(retries):
        r = sess.get(url, params=params, timeout=60)
        if r.status_code == 429:                     # rate limited
            wait = 3.0 * (attempt + 1)
            print(f"  429 rate-limited, backing off {wait:.0f}s", flush=True)
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"still rate-limited after {retries} attempts: {url}")


# ------------------------------------------------- response -> frame mapping
# Pure functions, unit-tested with canned fixtures (tests/test_alpaca_mapping.py)

def bars_json_to_frame(payload: dict) -> pl.DataFrame:
    """Map one /v2/stocks/bars page -> canonical bar frame.

    Payload shape: {"bars": {"AAPL": [{"t": "2024-01-02T14:30:00Z", "o":..,
    "h":.., "l":.., "c":.., "v":.., "n":.., "vw":..}, ...], ...},
    "next_page_token": ...}. Timestamps are RFC-3339 UTC -> ET naive.
    """
    bars = payload.get("bars") or {}
    rows = []
    for symbol, blist in bars.items():
        if not blist:
            continue
        for b in blist:
            rows.append({"ticker": symbol, "t": b["t"], "open": b["o"],
                         "high": b["h"], "low": b["l"], "close": b["c"],
                         "volume": b["v"]})
    if not rows:
        return pl.DataFrame(schema=BAR_SCHEMA)
    df = pl.DataFrame(rows)
    df = df.with_columns(et_naive_from_utc_string(pl.col("t")).alias("ts")).drop("t")
    return finalize_bars(df)


def news_json_to_frame(payload: dict) -> pl.DataFrame:
    """Map one /v1beta1/news page -> news frame (one row per article x symbol).

    Payload shape: {"news": [{"id":.., "headline":.., "created_at":
    "2024-01-02T13:05:00Z", "source": "benzinga", "symbols": ["AAPL","GME"],
    "url":..}, ...], "next_page_token": ...}
    """
    items = payload.get("news") or []
    rows = []
    for it in items:
        for sym in (it.get("symbols") or [None]):
            rows.append({
                "created_at": it.get("created_at"),
                "ticker": sym,
                "headline": it.get("headline"),
                "source": it.get("source"),
                "article_id": it.get("id"),
                "url": it.get("url"),
            })
    if not rows:
        return pl.DataFrame(schema=NEWS_SCHEMA)
    df = pl.DataFrame(rows, schema_overrides={"article_id": pl.Int64})
    df = df.with_columns(
        et_naive_from_utc_string(pl.col("created_at")).alias("ts")).drop("created_at")
    return df.select(list(NEWS_SCHEMA))


# ----------------------------------------------------------------- live jobs

def fetch_day_bars(sess, a: dict, symbols: list[str], d: Date) -> pl.DataFrame:
    """All 1-min bars (premarket 04:00 ET through postmarket) for one day."""
    frames = []
    url = f"{a['data_base']}/v2/stocks/bars"
    for i in range(0, len(symbols), SYMBOL_BATCH):
        batch = symbols[i:i + SYMBOL_BATCH]
        params = {
            "symbols": ",".join(batch),
            "timeframe": "1Min",
            # 04:00 ET premarket open .. 20:00 ET postmarket close, as UTC
            "start": f"{d}T04:00:00-05:00" if _is_est(d) else f"{d}T04:00:00-04:00",
            "end": f"{d}T20:00:00-05:00" if _is_est(d) else f"{d}T20:00:00-04:00",
            "feed": a.get("feed", "sip"),
            "adjustment": "raw",
            "limit": BAR_LIMIT,
        }
        token = None
        while True:
            if token:
                params["page_token"] = token
            payload = _get_json(sess, url, params)
            frames.append(bars_json_to_frame(payload))
            token = payload.get("next_page_token")
            time.sleep(REQ_SLEEP)
            if not token:
                break
    if not frames:
        return pl.DataFrame(schema=BAR_SCHEMA)
    return finalize_bars(pl.concat(frames))


def _is_est(d: Date) -> bool:
    """Rough EST/EDT switch (2nd Sun Mar .. 1st Sun Nov = EDT). Only used to
    build request windows, which we pad anyway -- bar timestamps themselves
    are converted exactly via zone-aware polars ops."""
    return not (Date(d.year, 3, 8 + (6 - Date(d.year, 3, 1).weekday()) % 7)
                <= d
                < Date(d.year, 11, 1 + (6 - Date(d.year, 11, 1).weekday()) % 7))


def download_bars(a: dict, symbols: list[str], start: Date, end: Date,
                  merge: bool = False) -> None:
    sess = _session(a)
    for d in _weekdays(start, end):
        out = BARS_DIR / f"{d:%Y-%m-%d}.parquet"
        if out.exists() and not merge:
            print(f"{d}: exists, skip (use --merge to union symbols)", flush=True)
            continue
        df = fetch_day_bars(sess, a, symbols, d)
        if df.is_empty():
            print(f"{d}: no bars (holiday?), skip", flush=True)
            continue
        if out.exists() and merge:
            df = finalize_bars(pl.concat([pl.read_parquet(out), df]))
        write_day_parquet(df, out)
        print(f"{d}: {df.height} rows, {df['ticker'].n_unique()} tickers -> {out.name}",
              flush=True)


def download_news(a: dict, start: Date, end: Date,
                  symbols: list[str] | None = None) -> None:
    sess = _session(a)
    url = f"{a['data_base']}/v1beta1/news"
    params: dict = {
        "start": f"{start}T00:00:00Z",
        "end": f"{end}T23:59:59Z",
        "limit": NEWS_LIMIT,
        "sort": "asc",
        "include_content": "false",
    }
    if symbols:
        params["symbols"] = ",".join(symbols)
    token, pages, frames = None, 0, []
    while True:
        if token:
            params["page_token"] = token
        payload = _get_json(sess, url, params)
        frames.append(news_json_to_frame(payload))
        pages += 1
        token = payload.get("next_page_token")
        if pages % 50 == 0:
            _append_news(frames)
            frames = []
            print(f"  ...{pages} pages archived", flush=True)
        time.sleep(REQ_SLEEP)
        if not token:
            break
    if frames:
        _append_news(frames)
    n = pl.read_parquet(NEWS_PARQUET).height if NEWS_PARQUET.exists() else 0
    print(f"news: {pages} pages -> {NEWS_PARQUET} now {n} rows", flush=True)


def _append_news(frames: list[pl.DataFrame]) -> None:
    new = pl.concat([f for f in frames if not f.is_empty()])
    if new.is_empty():
        return
    if NEWS_PARQUET.exists():
        new = pl.concat([pl.read_parquet(NEWS_PARQUET), new])
    new = new.unique(subset=["article_id", "ticker"], keep="first").sort("ts")
    NEWS_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    tmp = NEWS_PARQUET.with_suffix(".parquet.tmp")
    new.write_parquet(tmp)
    if pl.read_parquet(tmp).is_empty():
        raise IOError(f"read-back verification failed for {tmp}")
    tmp.replace(NEWS_PARQUET)


def _weekdays(start: Date, end: Date):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def _read_symbols(args) -> list[str]:
    if args.symbols_file:
        text = Path(args.symbols_file).read_text(encoding="utf-8")
        return [s.strip().upper() for s in text.replace(",", "\n").splitlines() if s.strip()]
    return [s.strip().upper() for s in args.symbols.split(",") if s.strip()]


# ------------------------------------------------------------------------ cli

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check-config", help="validate config.toml [alpaca]")

    p = sub.add_parser("bars", help="1-min SIP bars -> out/bars/{date}.parquet")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--symbols", help="comma-separated tickers")
    g.add_argument("--symbols-file", help="file with one ticker per line")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--merge", action="store_true",
                   help="union into existing day files instead of skipping")

    p = sub.add_parser("news", help="historical news -> out/news.parquet")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--symbols", help="optional comma-separated filter")

    args = ap.parse_args(argv)
    a = load_config()

    if args.cmd == "check-config":
        print(f"config    : {CONFIG_PATH}")
        print(f"data_base : {a['data_base']}  feed: {a.get('feed')}")
        print(f"keys      : {'SET' if have_keys(a) else 'MISSING (all fetches blocked)'}")
        return 0

    if not have_keys(a):
        raise SystemExit("no [alpaca] key_id/secret_key in config.toml -- "
                         "create a free account at alpaca.markets, then rerun")

    start, end = Date.fromisoformat(args.start), Date.fromisoformat(args.end)
    if args.cmd == "bars":
        download_bars(a, _read_symbols(args), start, end, merge=args.merge)
    elif args.cmd == "news":
        syms = [s.strip().upper() for s in args.symbols.split(",")] if args.symbols else None
        download_news(a, start, end, symbols=syms)
    return 0


if __name__ == "__main__":
    sys.exit(main())
