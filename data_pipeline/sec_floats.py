"""SEC company-facts shares-outstanding fetcher (point-in-time float proxy).

Pulls dei:EntityCommonStockSharesOutstanding from the free SEC XBRL
companyfacts API for a ticker list (or the entire SEC ticker->CIK map with
--all) and writes every historical value with its period end date to
data_pipeline/out/shares_outstanding.parquet:

    ticker      Utf8   (ticker as listed in the SEC map / as requested)
    cik         Int64
    period_end  Date   (dei "end" -- the as-of date of the share count)
    shares      Int64
    filed       Date   (when the filing hit EDGAR -- true point-in-time gate)
    form        Utf8   (10-K / 10-Q / ...)

The low-float filter downstream should join on period_end <= trade_date
(or filed <= trade_date for strict no-lookahead).

SEC fair-access rules: identifying User-Agent + <=10 req/s. We send
"daytrader-lab research fintechkyle@gmail.com" and sleep 0.12s per call.
Resumable: CIKs already fetched (recorded in cache/sec_done_ciks.txt, which
also covers CIKs that had no dei shares data) are skipped on re-run.

Usage (from repo root, venv python):
    python data_pipeline/sec_floats.py --tickers AAPL GME TRNR BYRN EDBL
    python data_pipeline/sec_floats.py --all            # ~10k CIKs, ~25 min
    python data_pipeline/sec_floats.py --all --limit 500
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import polars as pl
import requests

HERE = Path(__file__).resolve().parent
OUT_PARQUET = HERE / "out" / "shares_outstanding.parquet"
CACHE_DIR = HERE / "cache"
TICKER_MAP_CACHE = CACHE_DIR / "company_tickers.json"
DONE_CIKS_FILE = CACHE_DIR / "sec_done_ciks.txt"

USER_AGENT = "daytrader-lab research fintechkyle@gmail.com"
TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SLEEP_S = 0.12          # ~8 req/s, under SEC's 10 req/s cap
CHECKPOINT_EVERY = 25   # flush parquet every N CIKs so crashes lose little

SCHEMA = {
    "ticker": pl.Utf8,
    "cik": pl.Int64,
    "period_end": pl.Date,
    "shares": pl.Int64,
    "filed": pl.Date,
    "form": pl.Utf8,
}


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Encoding": "gzip, deflate"})
    return s


def _get_json(sess: requests.Session, url: str, retries: int = 3) -> dict | None:
    """GET with retry/backoff. Returns None on 404 (no facts for CIK)."""
    for attempt in range(retries):
        try:
            r = sess.get(url, timeout=30)
            if r.status_code == 404:
                return None
            if r.status_code in (403, 429, 503):
                wait = 2.0 * (attempt + 1)
                print(f"  HTTP {r.status_code}, backing off {wait:.0f}s", flush=True)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, json.JSONDecodeError) as e:
            if attempt == retries - 1:
                print(f"  giving up on {url}: {e}", flush=True)
                return None
            time.sleep(1.5 * (attempt + 1))
    return None


def load_ticker_map(sess: requests.Session, refresh: bool = False) -> dict[str, int]:
    """ticker -> CIK from the SEC master map (cached to disk)."""
    if TICKER_MAP_CACHE.exists() and not refresh:
        raw = json.loads(TICKER_MAP_CACHE.read_text(encoding="utf-8"))
    else:
        print(f"fetching {TICKER_MAP_URL}", flush=True)
        raw = _get_json(sess, TICKER_MAP_URL)
        if not raw:
            raise SystemExit("could not fetch SEC ticker map")
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        TICKER_MAP_CACHE.write_text(json.dumps(raw), encoding="utf-8")
    # {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}, ...}
    return {v["ticker"].upper(): int(v["cik_str"]) for v in raw.values()}


def extract_shares_rows(ticker: str, cik: int, facts: dict) -> list[dict]:
    """Pull every dei:EntityCommonStockSharesOutstanding observation."""
    try:
        units = facts["facts"]["dei"]["EntityCommonStockSharesOutstanding"]["units"]
    except (KeyError, TypeError):
        return []
    rows = []
    for unit_name, obs in units.items():   # normally just {"shares": [...]}
        for o in obs:
            end, val = o.get("end"), o.get("val")
            if end is None or val is None:
                continue
            rows.append({
                "ticker": ticker,
                "cik": cik,
                "period_end": end,
                "shares": int(val),
                "filed": o.get("filed"),
                "form": o.get("form"),
            })
    return rows


def _rows_to_frame(rows: list[dict]) -> pl.DataFrame:
    df = pl.DataFrame(rows, schema_overrides={"cik": pl.Int64, "shares": pl.Int64})
    return df.with_columns(
        pl.col("period_end").str.to_date("%Y-%m-%d", strict=False),
        pl.col("filed").str.to_date("%Y-%m-%d", strict=False),
    ).select(list(SCHEMA))


def _flush(existing: pl.DataFrame | None, rows: list[dict]) -> pl.DataFrame:
    new = _rows_to_frame(rows)
    df = pl.concat([existing, new]) if existing is not None and existing.height else new
    df = df.unique(subset=["cik", "ticker", "period_end", "shares", "filed"], keep="first")
    df = df.sort(["ticker", "period_end"])
    OUT_PARQUET.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_PARQUET.with_suffix(".parquet.tmp")
    df.write_parquet(tmp)
    if pl.read_parquet(tmp).is_empty():
        raise IOError("read-back verification failed for shares_outstanding.parquet")
    tmp.replace(OUT_PARQUET)
    return df


def load_done_ciks() -> set[int]:
    done: set[int] = set()
    if DONE_CIKS_FILE.exists():
        for line in DONE_CIKS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.isdigit():
                done.add(int(line))
    # also trust the parquet itself (in case the sidecar was lost)
    if OUT_PARQUET.exists():
        done |= set(pl.read_parquet(OUT_PARQUET)["cik"].unique().to_list())
    return done


def mark_done(cik: int) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with DONE_CIKS_FILE.open("a", encoding="utf-8") as f:
        f.write(f"{cik}\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--tickers", nargs="+", help="ticker symbols to fetch")
    g.add_argument("--all", action="store_true", help="every CIK in the SEC map")
    ap.add_argument("--limit", type=int, default=0, help="cap number of CIKs (with --all)")
    ap.add_argument("--refresh-map", action="store_true", help="re-download ticker map")
    ap.add_argument("--force", action="store_true", help="re-fetch even if CIK already done")
    args = ap.parse_args(argv)

    sess = _session()
    tmap = load_ticker_map(sess, refresh=args.refresh_map)

    if args.all:
        targets = sorted({(t, c) for t, c in tmap.items()})
        # one fetch per CIK; keep first ticker alphabetically as label
        seen: dict[int, str] = {}
        for t, c in targets:
            seen.setdefault(c, t)
        work = [(t, c) for c, t in seen.items()]
        if args.limit:
            work = work[: args.limit]
    else:
        work = []
        for t in args.tickers:
            t = t.upper()
            if t not in tmap:
                print(f"WARN: {t} not in SEC ticker map, skipping", flush=True)
                continue
            work.append((t, tmap[t]))

    done = set() if args.force else load_done_ciks()
    todo = [(t, c) for t, c in work if c not in done]
    print(f"{len(work)} targets, {len(work) - len(todo)} already done, {len(todo)} to fetch", flush=True)

    existing = pl.read_parquet(OUT_PARQUET) if OUT_PARQUET.exists() else None
    pending: list[dict] = []
    fetched = 0
    for i, (ticker, cik) in enumerate(todo, 1):
        facts = _get_json(sess, COMPANYFACTS_URL.format(cik=cik))
        rows = extract_shares_rows(ticker, cik, facts) if facts else []
        pending.extend(rows)
        mark_done(cik)
        fetched += 1
        print(f"[{i}/{len(todo)}] {ticker} CIK{cik:010d}: {len(rows)} observations", flush=True)
        if pending and fetched % CHECKPOINT_EVERY == 0:
            existing = _flush(existing, pending)
            pending = []
        time.sleep(SLEEP_S)

    if pending:
        existing = _flush(existing, pending)

    # summary: latest shares per requested ticker
    if existing is not None and not args.all:
        req = [t for t, _ in work]
        latest = (
            existing.filter(pl.col("ticker").is_in(req))
            .sort("period_end")
            .group_by("ticker")
            .last()
            .sort("ticker")
        )
        print("\nLatest shares outstanding:")
        for r in latest.iter_rows(named=True):
            print(f"  {r['ticker']:6s} {r['shares']:>16,}  as of {r['period_end']} "
                  f"(filed {r['filed']}, {r['form']})")
    total = existing.height if existing is not None else 0
    print(f"\n{OUT_PARQUET} -> {total} rows total")
    return 0


if __name__ == "__main__":
    sys.exit(main())
