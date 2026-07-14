"""Massive (ex-Polygon) flat-file bulk downloader -- SKELETON until keys arrive.

Verified against https://massive.com/docs/flat-files/quickstart (2026-07-12):
  S3-compatible endpoint : https://files.massive.com
  bucket                 : flatfiles
  key layout             : us_stocks_sip/minute_aggs_v1/{YYYY}/{MM}/{YYYY-MM-DD}.csv.gz
                           us_stocks_sip/day_aggs_v1/{YYYY}/{MM}/{YYYY-MM-DD}.csv.gz
  minute-aggs CSV columns: ticker, volume, open, close, high, low,
                           window_start (Unix NANOSECOND UTC), transactions
  (from https://massive.com/docs/flat-files/stocks/minute-aggregates)

Credentials come from data_pipeline/config.toml [massive] (see
config.example.toml). Everything except the network calls is unit-tested with
a synthetic fixture (tests/test_massive_convert.py); the S3 paths only run
once real keys exist.

Outputs:
  out/bars/{date}.parquet   canonical bar schema (bars_schema.py): ticker, ts
                            (ET naive), open, high, low, close, volume.
                            ALL tickers kept (incl. delisted); to keep size
                            sane, a ticker's day is kept only if it traded at
                            or below $50 at some point that day (min(close)
                            <= 50) -- per-TICKER filter, not per-row, so a
                            low-float that squeezes through $50 intraday
                            keeps its full contiguous tape.
  out/daily/{date}.parquet  grouped daily OHLCV (prior closes for gap math),
                            from day_aggs_v1 flat files (or REST grouped
                            endpoint with --rest).

Usage:
    python data_pipeline/massive_downloader.py check-config
    python data_pipeline/massive_downloader.py list-dates [--year 2026] [--dataset day_aggs_v1]
    python data_pipeline/massive_downloader.py download --start 2022-01-03 --end 2026-07-10 [--keep-raw]
    python data_pipeline/massive_downloader.py download-daily --start 2022-01-03 --end 2026-07-10
    python data_pipeline/massive_downloader.py convert-file cache/2026-01-05.csv.gz  # offline, no keys
Resume: any date whose output parquet already exists is skipped.
"""
from __future__ import annotations

import argparse
import gzip
import io
import sys
import tomllib
from datetime import date as Date, timedelta
from pathlib import Path

import polars as pl

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from bars_schema import (et_naive_from_epoch_ns, finalize_bars,  # noqa: E402
                         write_day_parquet)

CONFIG_PATH = HERE / "config.toml"
BARS_DIR = HERE / "out" / "bars"
DAILY_DIR = HERE / "out" / "daily"
RAW_DIR = HERE / "archive" / "massive"

DEFAULT_ENDPOINT = "https://files.massive.com"
DEFAULT_BUCKET = "flatfiles"
DEFAULT_REST_BASE = "https://api.massive.com"
MINUTE_PREFIX = "us_stocks_sip/minute_aggs_v1"
DAY_PREFIX = "us_stocks_sip/day_aggs_v1"
PRICE_CAP = 50.0

EXPECTED_CSV_COLUMNS = {"ticker", "volume", "open", "close", "high", "low",
                        "window_start", "transactions"}


# -------------------------------------------------------------------- config

def load_config() -> dict:
    if not CONFIG_PATH.exists():
        raise SystemExit(
            f"missing {CONFIG_PATH}\n"
            "copy config.example.toml -> config.toml and fill in [massive] keys"
        )
    with CONFIG_PATH.open("rb") as f:
        cfg = tomllib.load(f)
    m = cfg.get("massive", {})
    m.setdefault("endpoint", DEFAULT_ENDPOINT)
    m.setdefault("bucket", DEFAULT_BUCKET)
    m.setdefault("rest_base", DEFAULT_REST_BASE)
    return m


def have_s3_keys(m: dict) -> bool:
    return bool(m.get("access_key")) and bool(m.get("secret_key"))


def s3_client(m: dict):
    import boto3  # deferred: only needed for live S3 calls
    return boto3.client(
        "s3",
        endpoint_url=m["endpoint"],
        aws_access_key_id=m["access_key"],
        aws_secret_access_key=m["secret_key"],
    )


# ------------------------------------------------------------ csv -> parquet

def flat_file_key(dataset_prefix: str, d: Date) -> str:
    return f"{dataset_prefix}/{d:%Y}/{d:%m}/{d:%Y-%m-%d}.csv.gz"


def read_flat_csv(data: bytes | str | Path) -> pl.DataFrame:
    """Read a Massive flat-file csv(.gz) from bytes or a path."""
    if isinstance(data, (str, Path)):
        data = Path(data).read_bytes()
    if data[:2] == b"\x1f\x8b":                       # gzip magic
        data = gzip.decompress(data)
    df = pl.read_csv(io.BytesIO(data), infer_schema_length=1000)
    missing = EXPECTED_CSV_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"flat file missing expected columns: {sorted(missing)} "
                         f"(got {df.columns}) -- did the schema change?")
    return df


def convert_minute_csv(data: bytes | str | Path,
                       price_cap: float = PRICE_CAP) -> pl.DataFrame:
    """Massive minute-aggs csv.gz -> canonical bar frame.

    - window_start Unix-ns UTC -> ET wall time, tz-naive
    - keeps ALL tickers incl. delisted; drops only tickers that never traded
      at/below price_cap that day (per-ticker filter keeps tapes contiguous)
    """
    df = read_flat_csv(data)
    df = df.with_columns(et_naive_from_epoch_ns(pl.col("window_start")).alias("ts"))
    if price_cap is not None:
        df = df.filter(
            pl.col("close").min().over("ticker") <= price_cap
        )
    return finalize_bars(
        df.select("ticker", "ts", "open", "high", "low", "close", "volume"))


def convert_day_csv(data: bytes | str | Path) -> pl.DataFrame:
    """Massive day-aggs csv.gz -> daily OHLCV frame (no price filter --
    we need EVERY ticker's official close for gap math)."""
    df = read_flat_csv(data)
    df = df.with_columns(
        et_naive_from_epoch_ns(pl.col("window_start")).dt.date().alias("date"))
    return df.select(
        pl.col("ticker").cast(pl.Utf8), "date",
        *[pl.col(c).cast(pl.Float64) for c in ("open", "high", "low", "close", "volume")],
        pl.col("transactions").cast(pl.Int64),
    ).sort("ticker")


# ----------------------------------------------------------------- live jobs

def list_dates(m: dict, dataset_prefix: str, year: int | None = None) -> list[str]:
    """List available dates for a dataset by paging keys under its prefix."""
    cli = s3_client(m)
    prefix = f"{dataset_prefix}/{year}/" if year else f"{dataset_prefix}/"
    dates = []
    token = None
    while True:
        kw = dict(Bucket=m["bucket"], Prefix=prefix, MaxKeys=1000)
        if token:
            kw["ContinuationToken"] = token
        resp = cli.list_objects_v2(**kw)
        for obj in resp.get("Contents", []):
            name = obj["Key"].rsplit("/", 1)[-1]
            if name.endswith(".csv.gz"):
                dates.append(name[:-7])
        if not resp.get("IsTruncated"):
            break
        token = resp.get("NextContinuationToken")
    return sorted(dates)


def fetch_flat_file(m: dict, key: str) -> bytes | None:
    """Download one flat file to memory. None if the key doesn't exist
    (holiday / not yet published)."""
    import botocore.exceptions
    cli = s3_client(m)
    try:
        resp = cli.get_object(Bucket=m["bucket"], Key=key)
        return resp["Body"].read()
    except botocore.exceptions.ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code in ("NoSuchKey", "404"):
            return None
        raise


def iter_weekdays(start: Date, end: Date):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


def download_range(m: dict, start: Date, end: Date, keep_raw: bool = False,
                   price_cap: float = PRICE_CAP) -> None:
    """Minute aggs for a date range -> out/bars/{date}.parquet, resumable."""
    for d in iter_weekdays(start, end):
        out = BARS_DIR / f"{d:%Y-%m-%d}.parquet"
        if out.exists():
            print(f"{d} bars: exists, skip", flush=True)
            continue
        key = flat_file_key(MINUTE_PREFIX, d)
        raw = fetch_flat_file(m, key)
        if raw is None:
            print(f"{d} bars: no flat file (holiday?), skip", flush=True)
            continue
        if keep_raw:
            rp = RAW_DIR / "minute_aggs_v1" / f"{d:%Y-%m-%d}.csv.gz"
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_bytes(raw)
        bars = convert_minute_csv(raw, price_cap=price_cap)
        if bars.is_empty():
            print(f"{d} bars: converted to 0 rows?! not writing", flush=True)
            continue
        write_day_parquet(bars, out)
        print(f"{d} bars: {bars.height} rows, {bars['ticker'].n_unique()} tickers -> {out.name}",
              flush=True)


def download_daily_range(m: dict, start: Date, end: Date, use_rest: bool = False) -> None:
    """Grouped daily OHLCV -> out/daily/{date}.parquet, resumable."""
    for d in iter_weekdays(start, end):
        out = DAILY_DIR / f"{d:%Y-%m-%d}.parquet"
        if out.exists():
            print(f"{d} daily: exists, skip", flush=True)
            continue
        if use_rest:
            df = fetch_grouped_daily_rest(m, d)
        else:
            raw = fetch_flat_file(m, flat_file_key(DAY_PREFIX, d))
            df = convert_day_csv(raw) if raw is not None else None
        if df is None or df.is_empty():
            print(f"{d} daily: no data, skip", flush=True)
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".parquet.tmp")
        df.write_parquet(tmp)
        if pl.read_parquet(tmp).is_empty():
            raise IOError(f"read-back verification failed for {tmp}")
        tmp.replace(out)
        print(f"{d} daily: {df.height} tickers -> {out.name}", flush=True)


def fetch_grouped_daily_rest(m: dict, d: Date) -> pl.DataFrame | None:
    """REST fallback: /v2/aggs/grouped/locale/us/market/stocks/{date}
    (unadjusted -- splits handled downstream; pre-adjusted data corrupts
    gap math per research/04)."""
    import requests
    if not m.get("api_key"):
        raise SystemExit("--rest requires [massive] api_key in config.toml")
    url = f"{m['rest_base']}/v2/aggs/grouped/locale/us/market/stocks/{d:%Y-%m-%d}"
    r = requests.get(url, params={"adjusted": "false", "apiKey": m["api_key"]},
                     timeout=60)
    r.raise_for_status()
    results = r.json().get("results") or []
    if not results:
        return None
    rows = [{"ticker": x.get("T"), "date": d, "open": x.get("o"),
             "high": x.get("h"), "low": x.get("l"), "close": x.get("c"),
             "volume": x.get("v"), "transactions": x.get("n")} for x in results]
    return pl.DataFrame(rows).sort("ticker")


# ------------------------------------------------------------------------ cli

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check-config", help="validate config.toml and report key status")

    p = sub.add_parser("list-dates", help="list available flat-file dates (needs keys)")
    p.add_argument("--dataset", default="minute_aggs_v1",
                   choices=["minute_aggs_v1", "day_aggs_v1"])
    p.add_argument("--year", type=int)

    p = sub.add_parser("download", help="minute aggs -> out/bars/{date}.parquet")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--keep-raw", action="store_true",
                   help="also keep raw csv.gz under archive/massive/ (disk-hungry)")
    p.add_argument("--price-cap", type=float, default=PRICE_CAP)

    p = sub.add_parser("download-daily", help="day aggs -> out/daily/{date}.parquet")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--rest", action="store_true",
                   help="use REST grouped-daily endpoint instead of flat files")

    p = sub.add_parser("convert-file", help="offline: convert a local minute csv.gz")
    p.add_argument("path")
    p.add_argument("--price-cap", type=float, default=PRICE_CAP)
    p.add_argument("--out", help="output parquet (default out/bars/<stem>.parquet)")

    args = ap.parse_args(argv)

    if args.cmd == "convert-file":       # works with zero keys/config
        src = Path(args.path)
        bars = convert_minute_csv(src, price_cap=args.price_cap)
        out = Path(args.out) if args.out else BARS_DIR / (src.name.split(".")[0] + ".parquet")
        write_day_parquet(bars, out)
        print(f"{src} -> {out} ({bars.height} rows, {bars['ticker'].n_unique()} tickers)")
        return 0

    m = load_config()
    if args.cmd == "check-config":
        print(f"config       : {CONFIG_PATH}")
        print(f"endpoint     : {m['endpoint']}  bucket: {m['bucket']}")
        print(f"s3 keys      : {'SET' if have_s3_keys(m) else 'MISSING (flat files blocked)'}")
        print(f"rest api_key : {'SET' if m.get('api_key') else 'MISSING (grouped REST blocked)'}")
        return 0

    if not have_s3_keys(m):
        raise SystemExit("no [massive] access_key/secret_key in config.toml -- "
                         "subscribe at massive.com, then rerun")

    if args.cmd == "list-dates":
        prefix = f"us_stocks_sip/{args.dataset}"
        dates = list_dates(m, prefix, year=args.year)
        print(f"{len(dates)} dates available under {prefix}"
              + (f" year={args.year}" if args.year else ""))
        if dates:
            print(f"  first {dates[0]}  last {dates[-1]}")
        return 0

    start, end = Date.fromisoformat(args.start), Date.fromisoformat(args.end)
    if args.cmd == "download":
        download_range(m, start, end, keep_raw=args.keep_raw, price_cap=args.price_cap)
    elif args.cmd == "download-daily":
        download_daily_range(m, start, end, use_rest=args.rest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
