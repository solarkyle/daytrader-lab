"""Daily archiver for Nasdaq trading halts + SSR (short sale circuit breaker).

Why: nasdaqtrader.com only retains ~1 year of halt history and SSR daily
files eventually rot -- PLAN.md says archive daily starting NOW.

What it does per run:
  1. Trading halts -- fetches the live RSS snapshot
     https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts
     (NOTE: the site sits behind Incapsula bot protection and returns an empty
     challenge page to non-browser User-Agents, so we send a browser UA),
     saves the raw XML to archive/halts/tradehalts_{YYYYMMDD_HHMMSS}.xml and
     append-parses items into out/halts.parquet (deduped).
  2. SSR -- fetches the daily short-sale-restriction file
     https://www.nasdaqtrader.com/dynamic/symdir/shorthalts/shorthalts{yyyymmdd}.txt
     (verified live 2026-07-12; CSV header: Symbol,Security Name,Market
     Category,Trigger Time; the file for date D lists restrictions in effect
     on D, including carry-overs triggered on D-1), saves raw to
     archive/ssr/shorthalts_{yyyymmdd}.txt and append-parses into
     out/ssr.parquet (deduped). Weekends/holidays return an HTML error page,
     which we detect and skip cleanly.

Designed to be run once daily (after market close) by Windows Task Scheduler
-- see register_archiver_task.md. Safe to run multiple times a day (halts RSS
snapshots accumulate intraday states; SSR raw files are skipped if already
archived unless --force).

Usage:
    python data_pipeline/halt_ssr_archiver.py                 # today
    python data_pipeline/halt_ssr_archiver.py --date 2026-07-10
    python data_pipeline/halt_ssr_archiver.py --backfill 7    # last 7 calendar days of SSR
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from datetime import date as Date, datetime, timedelta
from pathlib import Path

import polars as pl
import requests

HERE = Path(__file__).resolve().parent
HALT_RAW_DIR = HERE / "archive" / "halts"
SSR_RAW_DIR = HERE / "archive" / "ssr"
HALTS_PARQUET = HERE / "out" / "halts.parquet"
SSR_PARQUET = HERE / "out" / "ssr.parquet"

RSS_URL = "https://www.nasdaqtrader.com/rss.aspx?feed=tradehalts"
SSR_URL = "https://www.nasdaqtrader.com/dynamic/symdir/shorthalts/shorthalts{ymd}.txt"
NDAQ_NS = "{http://www.nasdaqtrader.com/}"

# Incapsula blocks obvious bots; a browser UA is required for the RSS feed.
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

HALT_SCHEMA = {
    "symbol": pl.Utf8,
    "issue_name": pl.Utf8,
    "market": pl.Utf8,
    "reason_code": pl.Utf8,
    "halt_ts": pl.Datetime("us"),        # ET naive: HaltDate + HaltTime
    "pause_threshold_price": pl.Float64,
    "resumption_date": pl.Date,
    "resumption_quote_time": pl.Utf8,
    "resumption_trade_time": pl.Utf8,
    "fetched_at": pl.Datetime("us"),
}

SSR_SCHEMA = {
    "symbol": pl.Utf8,
    "security_name": pl.Utf8,
    "market_category": pl.Utf8,
    "trigger_ts": pl.Datetime("us"),     # ET naive
    "file_date": pl.Date,                # date the restriction file applies to
}


def _get(url: str, timeout: int = 30) -> requests.Response:
    return requests.get(url, headers={"User-Agent": BROWSER_UA,
                                      "Accept": "*/*"}, timeout=timeout)


# ---------------------------------------------------------------- halts (RSS)

def fetch_halts_rss() -> bytes | None:
    r = _get(RSS_URL)
    if r.status_code != 200 or b"<rss" not in r.content[:2000]:
        print(f"WARN: halts RSS fetch failed (HTTP {r.status_code}, "
              f"{len(r.content)} bytes) -- Incapsula challenge?", flush=True)
        return None
    return r.content


def parse_halts_rss(xml_bytes: bytes, fetched_at: datetime) -> pl.DataFrame:
    root = ET.fromstring(xml_bytes.decode("utf-8-sig", errors="replace"))
    rows = []
    for item in root.iter("item"):
        def g(tag: str) -> str:
            el = item.find(NDAQ_NS + tag)
            return (el.text or "").strip() if el is not None and el.text else ""
        halt_date, halt_time = g("HaltDate"), g("HaltTime")
        ts = None
        if halt_date and halt_time:
            try:
                ts = datetime.strptime(f"{halt_date} {halt_time[:8]}",
                                       "%m/%d/%Y %H:%M:%S")
            except ValueError:
                pass
        res_date = None
        if g("ResumptionDate"):
            try:
                res_date = datetime.strptime(g("ResumptionDate"), "%m/%d/%Y").date()
            except ValueError:
                pass
        thr = g("PauseThresholdPrice")
        rows.append({
            "symbol": g("IssueSymbol"),
            "issue_name": g("IssueName"),
            "market": g("Market"),
            "reason_code": g("ReasonCode"),
            "halt_ts": ts,
            "pause_threshold_price": float(thr) if thr else None,
            "resumption_date": res_date,
            "resumption_quote_time": g("ResumptionQuoteTime") or None,
            "resumption_trade_time": g("ResumptionTradeTime") or None,
            "fetched_at": fetched_at,
        })
    if not rows:
        return pl.DataFrame(schema=HALT_SCHEMA)
    return pl.DataFrame(rows, schema_overrides=HALT_SCHEMA).select(list(HALT_SCHEMA))


def archive_halts(now: datetime) -> int:
    xml_bytes = fetch_halts_rss()
    if xml_bytes is None:
        return 0
    HALT_RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = HALT_RAW_DIR / f"tradehalts_{now:%Y%m%d_%H%M%S}.xml"
    raw_path.write_bytes(xml_bytes)
    if raw_path.stat().st_size == 0:
        raise IOError(f"wrote empty raw halt file {raw_path}")
    df = parse_halts_rss(xml_bytes, fetched_at=now.replace(microsecond=0))
    n = _append_dedupe(HALTS_PARQUET, df, HALT_SCHEMA,
                       # a halt event is identified by symbol+time+reason; the
                       # resumption fields fill in on later snapshots, so keep
                       # the LAST (most complete) version of each event.
                       keys=["symbol", "halt_ts", "reason_code"], keep="last")
    print(f"halts: RSS snapshot -> {raw_path.name} ({df.height} items), "
          f"halts.parquet now {n} rows", flush=True)
    return df.height


# ------------------------------------------------------------------ SSR files

def fetch_ssr_file(d: Date) -> bytes | None:
    """Daily shorthalts file; None when missing (weekend/holiday/not posted)."""
    r = _get(SSR_URL.format(ymd=f"{d:%Y%m%d}"))
    head = r.content[:200].lstrip()
    if r.status_code != 200 or not head.startswith(b"Symbol,"):
        return None
    return r.content


def parse_ssr_csv(raw: bytes, file_date: Date) -> pl.DataFrame:
    df = pl.read_csv(raw, infer_schema_length=0)  # all Utf8; quoted names ok
    df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]
    need = {"symbol", "security_name", "market_category", "trigger_time"}
    if not need.issubset(df.columns):
        raise ValueError(f"unexpected SSR columns: {df.columns}")
    # last line of each file is a creation-timestamp trailer, e.g.
    # "20260710163012" with no other fields -- drop it
    df = df.filter(pl.col("trigger_time").is_not_null()
                   & ~pl.col("symbol").str.contains(r"^\d{8,}$"))
    return df.select(
        pl.col("symbol").str.strip_chars(),
        pl.col("security_name").str.strip_chars(),
        pl.col("market_category").str.strip_chars(),
        pl.col("trigger_time").str.strip_chars()
          .str.to_datetime("%m/%d/%Y %I:%M:%S %p", time_unit="us", strict=False)
          .alias("trigger_ts"),
        pl.lit(file_date).alias("file_date"),
    )


def archive_ssr(d: Date, force: bool = False) -> int:
    SSR_RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = SSR_RAW_DIR / f"shorthalts_{d:%Y%m%d}.txt"
    if raw_path.exists() and raw_path.stat().st_size > 0 and not force:
        raw = raw_path.read_bytes()
        print(f"ssr {d}: already archived ({raw_path.name}), re-parsing", flush=True)
    else:
        raw = fetch_ssr_file(d)
        if raw is None:
            print(f"ssr {d}: no file (weekend/holiday/not yet posted)", flush=True)
            return 0
        raw_path.write_bytes(raw)
        if raw_path.stat().st_size == 0:
            raise IOError(f"wrote empty raw SSR file {raw_path}")
    df = parse_ssr_csv(raw, file_date=d)
    n = _append_dedupe(SSR_PARQUET, df, SSR_SCHEMA,
                       keys=["symbol", "trigger_ts", "file_date"], keep="first")
    print(f"ssr {d}: {raw_path.name} ({df.height} symbols), "
          f"ssr.parquet now {n} rows", flush=True)
    return df.height


# ------------------------------------------------------------------- plumbing

def _append_dedupe(path: Path, new: pl.DataFrame, schema: dict,
                   keys: list[str], keep: str) -> int:
    new = new.select([pl.col(c).cast(t) for c, t in schema.items()])
    if path.exists():
        old = pl.read_parquet(path)
        new = pl.concat([old, new], how="vertical_relaxed")
    new = new.unique(subset=keys, keep=keep).sort(keys[:2])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    new.write_parquet(tmp)
    if pl.read_parquet(tmp).height != new.height:
        raise IOError(f"read-back verification failed for {tmp}")
    tmp.replace(path)
    return new.height


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--date", help="SSR file date YYYY-MM-DD (default today)")
    ap.add_argument("--backfill", type=int, default=0,
                    help="also fetch SSR files for the previous N calendar days")
    ap.add_argument("--force", action="store_true", help="re-download raw SSR files")
    ap.add_argument("--skip-halts", action="store_true")
    ap.add_argument("--skip-ssr", action="store_true")
    args = ap.parse_args(argv)

    now = datetime.now()
    target = Date.fromisoformat(args.date) if args.date else now.date()

    ok = True
    if not args.skip_halts:
        try:
            archive_halts(now)
        except Exception as e:
            print(f"ERROR archiving halts: {e}", flush=True)
            ok = False
    if not args.skip_ssr:
        dates = [target - timedelta(days=i) for i in range(args.backfill + 1)]
        for d in sorted(dates):
            try:
                archive_ssr(d, force=args.force)
            except Exception as e:
                print(f"ERROR archiving SSR {d}: {e}", flush=True)
                ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
