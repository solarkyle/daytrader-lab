# data_pipeline

Data acquisition for the daytrader-lab harness (PLAN.md Phase 3). Four
independent components; two run today with zero keys, two are ready-to-go
skeletons that activate the moment API keys land in `config.toml`.

All bar outputs share ONE canonical schema (`bars_schema.py`, kept in
lock-step with `engine/schema.py` by a unit test): per-day parquet at
`out/bars/{YYYY-MM-DD}.parquet` with `ticker, ts (ET wall time, tz-naive),
open, high, low, close, volume` — the universe builder downstream never needs
to know which vendor a day came from.

Run everything with the venv python and UTF-8:

```bash
cd daytrader-lab
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe data_pipeline/<script>.py ...
```

## 1. sec_floats.py — point-in-time shares outstanding (WORKS NOW, no keys)

Pulls `dei:EntityCommonStockSharesOutstanding` (every historical observation,
with period-end AND filed dates) from the free SEC companyfacts API into
`out/shares_outstanding.parquet`. This is the low-float filter's input:
join on `period_end <= trade_date` (or `filed <= trade_date` for strict
no-lookahead). Float ≈ outstanding × (1 − insider%) per research/04.

```bash
python data_pipeline/sec_floats.py --tickers AAPL GME TRNR
python data_pipeline/sec_floats.py --all              # every CIK (~10k, ~25 min)
```

Sends the required SEC User-Agent, sleeps 0.12 s/call (<10 req/s), checkpoints
every 25 CIKs, and resumes: already-fetched CIKs (tracked in
`cache/sec_done_ciks.txt` + the parquet itself) are skipped; `--force` refetches.

## 2. halt_ssr_archiver.py — Nasdaq halts + SSR daily archiver (WORKS NOW)

Nasdaq only retains ~1 yr of halt history, so this must run daily from now on.

- Halts: live RSS snapshot (`rss.aspx?feed=tradehalts`; needs the browser
  User-Agent the script sends — the site's Incapsula layer blocks plain
  clients) → raw XML in `archive/halts/`, parsed-append into
  `out/halts.parquet` (symbol, reason_code, halt_ts, resumption fields;
  deduped per halt event, later snapshots fill in resumption times).
- SSR: `dynamic/symdir/shorthalts/shorthalts{yyyymmdd}.txt` (URL verified
  live) → raw in `archive/ssr/`, parsed into `out/ssr.parquet` (symbol,
  trigger_ts, file_date). File for date D = restrictions in effect on D,
  incl. carry-overs triggered on D−1. Weekends/holidays skip cleanly; the
  files' trailing timestamp line is stripped.

```bash
python data_pipeline/halt_ssr_archiver.py                # today
python data_pipeline/halt_ssr_archiver.py --backfill 7   # catch-up
```

Schedule it daily: see `register_archiver_task.md` (exact `schtasks` command;
intentionally NOT auto-registered).

## 3. massive_downloader.py — Massive (ex-Polygon) flat files (NEEDS KEYS)

Bulk downloader for `us_stocks_sip/minute_aggs_v1` + `day_aggs_v1` over the
S3-compatible endpoint (verified from massive.com docs: endpoint
`https://files.massive.com`, bucket `flatfiles`, keys
`us_stocks_sip/minute_aggs_v1/{YYYY}/{MM}/{YYYY-MM-DD}.csv.gz`).

- `download` → `out/bars/{date}.parquet`, canonical schema, resumable (skips
  existing dates). Keeps ALL tickers incl. delisted; to keep size sane it
  drops only tickers that never traded ≤ $50 that day (per-TICKER filter, so
  a low-float squeezing through $50 intraday keeps its full tape).
- `download-daily` → `out/daily/{date}.parquet` — every ticker's official
  UNADJUSTED daily OHLCV (prior closes for gap math; adjust via splits table
  downstream, never pre-adjusted). `--rest` switches to the REST
  grouped-daily endpoint if flat-file creds lag.
- `convert-file` works today with zero keys (used by the unit tests).

```bash
python data_pipeline/massive_downloader.py check-config
python data_pipeline/massive_downloader.py list-dates --year 2026
python data_pipeline/massive_downloader.py download --start 2022-01-03 --end 2026-07-10
python data_pipeline/massive_downloader.py download-daily --start 2022-01-03 --end 2026-07-10
```

## 4. alpaca_downloader.py — Alpaca bars + news (NEEDS KEYS, free account)

$0 fallback / gap-filler (caveat: spotty delisted coverage → survivorship
risk, per research/04) plus the news feed we want regardless.

- `bars`: `/v2/stocks/bars`, `feed=sip adjustment=raw timeframe=1Min`,
  premarket 04:00 ET included, paginated, 429-backoff, chunked per day →
  same `out/bars/{date}.parquet` schema as Massive. Resumable; `--merge`
  unions extra symbols into existing day files.
- `news`: `/v1beta1/news` (Benzinga, back to ~2015, free) →
  `out/news.parquet` (ts, ticker, headline, source, article_id, url; one row
  per article × symbol, deduped), checkpointed every 50 pages.

```bash
python data_pipeline/alpaca_downloader.py check-config
python data_pipeline/alpaca_downloader.py bars --symbols GME,PHUN --start 2024-01-02 --end 2024-01-05
python data_pipeline/alpaca_downloader.py news --start 2015-01-01 --end 2026-07-12
```

## Keys / config

Copy `config.example.toml` → `config.toml` (gitignored — see `.gitignore`)
and fill in `[massive]` (S3 access/secret + REST api_key from the dashboard
after subscribing to Stocks Starter $29/mo) and/or `[alpaca]` (free account
key_id/secret_key). `check-config` on either script reports what's usable.

### What activates when keys arrive

| Key | Unblocks |
|---|---|
| `[massive]` access/secret | `list-dates`, `download` (5 yr 1-min bars incl. delisted), `download-daily` |
| `[massive]` api_key | `download-daily --rest` fallback |
| `[alpaca]` key_id/secret | `bars` (SIP 1-min back to 2016), `news` (2015+) |

Everything else (SEC floats, halt/SSR archiving, csv→parquet conversion,
all unit tests) already runs with no keys.

## Tests

```bash
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest data_pipeline/tests -q
```

21 tests: schema lock-step with `engine/schema.py`, UTC→ET conversion (EST &
EDT), Massive csv.gz fixture conversion (price-cap semantics, schema-drift
detection), Alpaca bars/news JSON mapping (incl. "same shape as Massive"
guarantee), halt-RSS and SSR-CSV parsing fixtures from live responses.

## Layout

```
data_pipeline/
  bars_schema.py            shared canonical bar schema + tz helpers
  sec_floats.py             SEC shares-outstanding fetcher
  halt_ssr_archiver.py      daily Nasdaq halts + SSR archiver
  massive_downloader.py     Massive flat-file bulk downloader (skeleton)
  alpaca_downloader.py      Alpaca bars + news downloader (skeleton)
  config.example.toml       template; copy to config.toml (gitignored)
  register_archiver_task.md schtasks command for daily scheduling
  out/                      parquet outputs (bars/, daily/, *.parquet)
  archive/                  raw halt XML + SSR txt files (source of truth)
  cache/                    SEC ticker map + resume bookkeeping
  tests/                    pytest suite (offline, fixture-based)
```
