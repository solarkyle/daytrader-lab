# Data + Backtesting + Paper-Trading Stack for Small-Cap Intraday Momentum (verified July 2026)
(Research agent output, 2026-07-12. Verbatim.)

Big context shift first: **Polygon.io rebranded to Massive (massive.com) in 2026** — polygon.io URLs 301-redirect there; product/pricing structure is unchanged. Also: **the PDT rule was eliminated effective June 4, 2026** (details in §4).

---

## 1. Historical Intraday Data

| Provider | 1-min depth | Pre/post-market | Delisted | Cost | Rate limits | Local storage license |
|---|---|---|---|---|---|---|
| **Massive (ex-Polygon)** | Starter: 5 yrs · Developer: 10 yrs · Advanced: back to 2003 | Yes (aggregates cover 4:00–20:00 ET) | **Yes** (full history incl. delisted; query via `active=false`) | Free / **$29** / $79 / $199 per mo | Free: 5 calls/min; paid: unlimited | Internal use OK; no redistribution |
| **Alpaca Data** | Minute bars **back to 2016** (SIP history even on free plan, if query `end` >=15 min old) | Yes | Undocumented/spotty — treat as survivorship-risky | **Free** (IEX RT + SIP historical); Algo Trader Plus **$99/mo** (RT SIP, 10k rpm) | Free: 200 req/min | Internal use |
| **Databento** | OHLCV-1m usage-priced per GB; 16+ yrs on L0 schemas, but **US-equities datasets are shallow** (Nasdaq ITCH from ~2018, consolidated EQUS newer) | Yes | Yes within dataset window | Usage-based + **$125 free credit** (6 mo); Standard **$179/mo** | Unlimited on plans | Internal use |
| **FirstRate Data** | **Back to Jan 2000**; 16,241 tickers incl. **7,000+ delisted** | Yes (extended-hours variants) | **Yes — best-in-class** | One-time bundle purchase (a few hundred $) + optional updates **$59.95/mo** (Stocks Complete) or $79.95/mo (Complete Intraday) | N/A — bulk CSV download | You own local copies; internal use |
| **Tiingo** | IEX intraday only — last ~2000 bars per resolution; **IEX prints only** (thin for small caps) | Partial | EOD yes; intraday no | Power **$30/mo** (10k req/hr, 40GB/mo) | 10k/hr, 100k/day | "Internal Use Only" |
| **EODHD** | 5-min/1-h from Oct 2020; 1-min availability varies by ticker | Yes where available | EOD-only pre-2018; intraday for delisted only from 2021 | EOD+Intraday **EUR 29.99/mo** | Fine for the tier | Internal use |
| **ThetaData** | Value: 1-min to 2021 (15-min delayed) · Standard: 1-min to 2016 (RT) · Pro: tick to 2012 (UTP; CTA symbols 2020+) | Yes | Yes within window | Free tier = 1yr EOD @20 req/min; stock-tier prices JS-gated on [pricing page](https://www.thetadata.net/pricing) (options tiers are $40/$80/$160 — stocks run cheaper) | Concurrency 2/4/8 | Internal use |
| **IBKR TWS API** | Years of 1-min, but ~2,000 bars/request + **60 requests/10 min pacing**; **no delisted tickers** | Yes (RTH flag) | **No** | Free w/ account | Severe pacing | Internal |
| **Yahoo (yfinance)** | **7 days** of 1-min (60 days for 2m–60m) | Yes flag | No | Free, unofficial | Aggressive rate-limiting since 2024–25 | None (ToS-gray) |

**Verdict for honest 2–4 yr small-cap gapper backtests:** **Massive (Polygon) Starter, $29/mo** is the sweet spot — 5 years of minute history, *all* US equities **including delisted**, premarket included, and **S3 flat files** (daily CSVs of every ticker's minute aggregates — [minute-aggregates docs](https://massive.com/docs/flat-files/stocks/minute-aggregates)) so you bulk-download once and cancel later if you want. See [shinathan/polygon.io-stock-database](https://github.com/shinathan/polygon.io-stock-database) for a proven pipeline building an all-US-stocks 1-min DB incl. delisted from this exact source. **FirstRate Data** is the runner-up if you prefer a one-time bulk CSV buy with 20+ years and explicit delisted coverage (best for deep history; less convenient to keep current). Alpaca free is a legitimate $0 fallback (2016+ SIP minute bars!) but its delisted coverage is unreliable -> survivorship bias for exactly the reverse-split-to-zero names you care about.

---

## 2. Scanning Data (reconstructing historical gap-scanner universes)

- **Yes, Massive/Polygon flat files suffice — but not the snapshot endpoints.** Snapshots are *current-state only*; you cannot query "the snapshot as of 2024-03-05 08:45." Reconstruction recipe: (1) **grouped-daily endpoint / day-aggs flat file** -> prior official close for every ticker; (2) **minute-agg flat files** -> premarket (4:00–9:29 ET) last price, high, and cumulative volume; (3) compute gap% vs prior close, filter price band ($1–$20), premarket $-volume threshold -> top-N gappers per day. One day = one flat file, so this is a simple polars groupby, not thousands of API calls.
- **Historical float (the hard one):** no cheap true point-in-time float feed exists.
  - **Free + point-in-time correct:** [SEC company facts API](https://www.sec.gov/edgar/sec-api-documentation) (`companyfacts.json` -> `dei:EntityCommonStockSharesOutstanding` per filing) gives shares outstanding per quarter back a decade+, free, no key. Float ~= outstanding x (1 - insider%) is an acceptable approximation for a low-float filter.
  - **Paid shortcuts:** [FMP historical share float](https://site.financialmodelingprep.com/developer/docs/company-historical-share-float) (float endpoint even on free tier; paid ~$22–70/mo), [sec-api.io float API](https://sec-api.io/docs/outstanding-shares-float-api) (per-filing records back to 2011, ~$100+/mo). Massive/Polygon reference gives *current* share counts only — not point-in-time.
- **News/catalysts:** **Alpaca News API is the steal** — Benzinga-powered, REST **historical back to 2015 + websocket, free** on the free data plan ([docs](https://docs.alpaca.markets/us/docs/historical-news-data)). Massive/Polygon includes a Benzinga-partnered news endpoint on paid plans. Benzinga direct is contact-sales enterprise pricing (thousands/yr) — skip.

---

## 3. Backtest Engines

- **nautilus_trader** — production-grade Rust core, event-driven, nanosecond clock, custom fill models, **Windows supported**, very active in 2026. But: steep API, heavy data-catalog ceremony, and equity mark-to-market curve still being refined ([issue #3899](https://github.com/nautechsystems/nautilus_trader/issues/3899), Apr 2026). Overkill for iterating gap strategies daily.
- **vectorbt (OSS)** — maintenance-only now; blazing for vectorized sweeps, awkward for path-dependent intraday logic (halts, scaled exits, per-day universes). **vectorbt PRO** — proprietary successor, membership-gated pricing (reported ~$20/mo; site hides prices behind signup).
- **backtesting.py** — simplest API alive, great for single-symbol prototyping; but single-asset, no daily-universe or session concepts.
- **LEAN CLI** — free engine, but local data means the QC market: paid Security Master subscription + 5–10 cents per ticker-day file. Cost and friction stack up fast for thousands of small-cap ticker-days. Poor fit.
- **zipline-reloaded** — bundle machinery is a chore, ecosystem shrinking. Skip.

**Recommendation: a thin custom polars/numpy event-loop as primary, with backtesting.py for quick single-name prototypes.** Justification: small-cap gap trading needs things *no* framework gives you out of the box — a per-day scanned universe, halt detection, SSR-aware short logic, and a deliberately pessimistic fill model — so you'd write the hard 30% yourself anyway while fighting the framework's other 70%. A ~300-line engine (load day's parquet -> iterate minutes -> strategy callback -> fill simulator -> trade log) is transparent, fast on 4 years of data, and exactly the kind of code AI agents iterate on reliably (no exotic framework APIs to hallucinate). Graduate to nautilus_trader only if/when you need backtest-live code parity for live deployment.

---

## 4. Paper + Live Execution

- **Alpaca paper (free):** orders matched against **NBBO price but NOT quote size** — you can "fill" 50k shares of a stock showing 200 on the ask; random 10% partial fills; no queue position, no real slippage, **no halt simulation** ([docs](https://docs.alpaca.markets/us/docs/paper-trading)). For low-float momentum this is *wildly* optimistic — real entries chase 1–3% through thin books and halts trap you.
- **IBKR paper:** own fill simulator, somewhat more conservative, simulates some liquidity constraints; requires TWS/Gateway running. Better shorting realism story for eventual live (IBKR actually has borrows on small caps; Alpaca's easy-to-borrow list is thin).
- **Tradier:** $0 equity commissions ($10/mo Pro for unlimited + options $0.35/contract), free API + websocket, free sandbox — fine, but nothing it does better than Alpaca for this use case ([pricing](https://tradier.com/individuals/pricing)).
- **PDT rule: GONE.** FINRA [Regulatory Notice 26-10](https://www.finra.org/rules-guidance/notices/26-10): effective **June 4, 2026**, the $25k pattern-day-trader minimum and day-trade counting are replaced by real-time intraday margin standards. **Caveat:** brokers may phase in until **Oct 20, 2027** — verify whether Alpaca/IBKR have flipped the switch on your account before assuming unlimited day trades under $25k. Cash accounts were never subject to PDT (only T+1 settlement / good-faith-violation limits).
- **Mitigation for fill realism (do this in the backtester AND when reading paper results):** enter at **ask + 0.5–2% slippage** scaled by spread and 1-min volatility; cap fills at **1–5% of bar volume**; assume worst-price fills on stop-outs; treat any minute with a >=5-min tape gap as a halt (no exit possible until reopen, reopen at reopen price); haircut shorts by borrow availability/fees. Log paper "intended vs filled" daily and recalibrate.

---

## 5. Halts / SSR / Corporate Actions

- **Halts (LULD):** [NasdaqTrader Trading Halt History](https://www.nasdaqtrader.com/trader.aspx?id=TradingHaltHistory) — searchable/downloadable history (~1 year retained; **start archiving daily now**), halt codes incl. LUDP volatility pauses ([code definitions](https://www.nasdaqtrader.com/trader.aspx?id=tradehaltcodes)); [NYSE halts](https://www.nyse.com/trade-halt) for CTA names. For deeper history, infer halts from >=5-min gaps in minute bars — works well in practice.
- **SSR:** [Nasdaq Short Sale Circuit Breaker files](https://www.nasdaqtrader.com/trader.aspx?id=shortsalecircuitbreaker) — daily downloadable files (symbol, trigger time), archived by date; [ssrlist.com](https://ssrlist.com/) as a convenience tracker. You can also *derive* SSR: triggered on a 10% intraday drop vs prior close, lasts through next day.
- **Splits (critical — low-floats reverse-split constantly):** Massive/Polygon `v3/reference/splits` (included even on free tier), FMP splits, or [Alpaca corporate actions API](https://docs.alpaca.markets/reference/corporateactions-1) (free, back to April 2020 — splits/dividends/mergers/spinoffs, but **no delisting events**). Store bars **unadjusted** + a splits table; adjust on the fly — pre-adjusted data silently corrupts gap math.
- **Delistings:** Massive/Polygon `v3/reference/tickers?active=false` (includes `delisted_utc`), FMP delisted-companies endpoint, or SEC EDGAR Form 25 filings. FirstRate bundles ship delisted tickers as separate files.

---

## Recommended Stacks

### (a) $0 budget
**Alpaca free data** (SIP minute bars 2016->now, premarket included, 200 req/min — just keep query `end` >=15 min old) + **Alpaca News** (Benzinga, 2015+, free) + **SEC companyfacts** for shares outstanding + **Nasdaq halt/SSR pages archived daily** + **Alpaca corporate actions** for splits + **custom polars engine** + **Alpaca paper**. Known hole: delisted-ticker coverage -> mitigate by pulling the delisted universe list from Polygon free reference / FMP free tier so you at least *know* what's missing. Total: $0.

### (b) $30–80/month (recommended)
**Massive (Polygon) Starter — $29/mo** for data (flat-file bulk minute aggs, 5 yrs, delisted + premarket included) + everything else from stack (a) free (Alpaca news/paper/corp-actions, SEC floats, Nasdaq halts) + **custom polars event-loop engine** + **Alpaca paper -> live** (IBKR later if you need real small-cap short borrows). Total: **$29/mo**, leaving budget headroom for Algo Trader Plus ($99) or FirstRate deep history later. Runs fine on the Windows PC; Lightsail box only needed for the live/paper bot loop.

**First 5 setup steps:**
1. Subscribe to Massive Stocks Starter ($29), grab API key + S3 flat-file credentials from the dashboard.
2. Bulk-sync `us_stocks_sip/minute_aggs_v1/` and `day_aggs_v1/` for 2022->2026 to the Windows box (`aws s3 sync` against their endpoint), convert to per-day Parquet with polars (~this is the whole historical DB; budget tens of GB).
3. Build the universe job: for each date, prior close from day-aggs + premarket (4:00–9:29) last/high/volume from minute-aggs -> `gappers.parquet` (top-N by gap% with price/volume filters); join shares outstanding from SEC companyfacts and splits from `v3/reference/splits`; keep bars unadjusted.
4. Write the ~300-line event-loop backtester (polars/numpy): minute iterator -> strategy callback -> pessimistic fill simulator (ask+slippage, <=2% bar-volume participation, gap-halt detection, SSR logic) -> trade log + per-day equity.
5. Stand up Alpaca paper on Lightsail: live scanner off Alpaca free websocket (IEX) + news stream, same strategy code path as backtest, and log intended-vs-filled on every order to calibrate the fill model before any real dollar.

**Sources:** [Massive pricing](https://massive.com/pricing) · [Massive flat files](https://massive.com/docs/flat-files/stocks/overview) · [Alpaca data plans](https://alpaca.markets/data) · [Alpaca history depth](https://alpaca.markets/support/alpaca-data-timeline) · [Alpaca paper docs](https://docs.alpaca.markets/us/docs/paper-trading) · [Alpaca news](https://docs.alpaca.markets/us/docs/historical-news-data) · [Databento pricing](https://databento.com/pricing) · [FirstRate bundles](https://firstratedata.com/bundle/all) · [Tiingo pricing](https://www.tiingo.com/about/pricing) · [EODHD pricing](https://eodhd.com/pricing) · [ThetaData subscriptions](https://docs.thetadata.us/Articles/Getting-Started/Subscriptions.html) · [IBKR historical limits](https://interactivebrokers.github.io/tws-api/historical_limitations.html) · [FINRA Notice 26-10](https://www.finra.org/rules-guidance/notices/26-10) · [Nasdaq halts](https://www.nasdaqtrader.com/trader.aspx?id=TradingHaltHistory) · [Nasdaq SSR](https://www.nasdaqtrader.com/trader.aspx?id=shortsalecircuitbreaker) · [FMP float](https://site.financialmodelingprep.com/developer/docs/stable/shares-float) · [sec-api.io float](https://sec-api.io/docs/outstanding-shares-float-api) · [nautilus_trader](https://github.com/nautechsystems/nautilus_trader) · [polygon stock DB pipeline](https://github.com/shinathan/polygon.io-stock-database) · [Tradier pricing](https://tradier.com/individuals/pricing) · [QC LEAN data costs](https://www.quantconnect.com/docs/v2/lean-cli/datasets/quantconnect/download-by-ticker/costs)
