# ML/RL for Intraday Equity Trading: Literature Survey (mid-2025 -> mid-2026, plus landmarks)
(Research agent output, 2026-07-12. Verbatim.)

## 1. Limit Order Book (LOB) Deep Learning — DeepLOB and successors

**DeepLOB** — Zhang, Zohren, Roberts, [arXiv:1808.03668](https://arxiv.org/abs/1808.03668) (landmark). CNN+LSTM on raw LOB levels; still the baseline every 2025-26 paper benchmarks against. Useful as baseline only — classification accuracy != tradable profit.

**TLOB: Transformer with Dual Attention** — Berti, Kasneci, [arXiv:2502.15757](https://arxiv.org/abs/2502.15757), [code](https://github.com/LeonardoBerti00/TLOB). SOTA on FI-2010. Two findings matter more than the architecture: (a) NASDAQ stocks far harder than FI-2010 (benchmark should be retired), (b) **predictability measurably declined over time (-6.68 F1 on newer data) — LOB alpha is being arbitraged away.**

**LiT: Limit Order Book Transformer** — [Frontiers in AI 2025](https://www.frontiersin.org/journals/artificial-intelligence/articles/10.3389/frai.2025.1616485/full). Patch-based transformer; marginal.

**Deep Limit Order Book Forecasting: A Microstructural Guide** — Briola, Bartolucci, Aste, [arXiv:2403.09267](https://arxiv.org/abs/2403.09267) + LOBFrame. Predictability is **stock-specific** (small-tick, information-rich stocks predict better) and **"high forecasting power does not necessarily correspond to actionable trading signals."** Evaluate probability of complete profitable transactions, not accuracy/F1. The best "guide" paper for whether LOB DL is worth our time.

**Short-Term Predictability of Returns in Order Book Markets** — Lucchese, Pakkanen, Veraart, [arXiv:2211.13777](https://arxiv.org/pdf/2211.13777). At high frequency, mid-price predictability is ubiquitous, but depends on representation (volume representation wins); lives at horizons of seconds to minutes.

**Deep Order Flow Imbalance** — Kolm, Turiel, Westray, [Mathematical Finance 33(4) 2023 / SSRN 3900141](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3900141) (landmark). 115 NASDAQ stocks. **Stationary order-flow features significantly beat raw order-book states**; simple nets on OFI ~= SOTA. Effective forecast horizon ~= two average price changes.

**T-KAN** — [arXiv:2601.02310]. Another FI-2010 leaderboard entry; skip.

**ICAIF'25 cross-asset order flow cluster** — multi-asset attention (Bandealinaeini et al.), constituents->index (Lee et al., KAIST), echoing [Cross-Impact of Order Flow Imbalance](https://arxiv.org/html/2112.13213v4) (Cont, Cucuringu, Zhang): cross-impact OFI adds forecasting power up to several minutes. ES/SPY/QQQ flow as feature for single-name intraday prediction has repeated independent support.

## 2. RL for trading and execution

- **RL for Trade Execution w/ Market and Limit Orders** [arXiv:2507.06345]; **Optimal Execution with RL** [arXiv:2411.06389]; **RL in Queue-Reactive Models** [arXiv:2511.15262]; **ABIDES-MARL** [arXiv:2511.02016]. Theme: execution-RL beats TWAP/VWAP in simulators, and **the simulator must react to the agent** or the policy is fiction. RL for *execution* is the credible use, not signal generation.
- **Right Place, Right Time** — Simudyne, [ICAIF'25 / arXiv:2510.22206]. Same lesson, industrial version.
- **Learning to Scalp** — Rangarajan, Ventre (KCL), ICAIF'25. In-sim only; watch, don't copy.
- **JaxMARL-HFT** — Oxford, [arXiv:2511.02136]. GPU-parallel LOB RL env from real message data. Best open infra if we ever train LOB-level RL; overkill for minute bars.
- **MacroHFT** — [KDD 2024, arXiv:2406.14537], [code](https://github.com/ZONG0004/MacroHFT). Minute-level crypto: regime-specialized sub-agents + memory hyper-agent beats PPO/DQN. **The regime-conditioned ensemble-of-policies pattern is the transferable idea.**
- **FinRL Contests ensembles** — [arXiv:2501.10709], [arXiv:2504.02281]. **Ensembles of PPO/SAC/DDPG beat any single RL agent** — half the return volatility, +0.21 Sharpe, -4.2% MDD. If using DRL at all, ensemble across seeds/algorithms.
- **DRL with Positional Context** — [arXiv:2406.08013]. Include unrealized P&L, time-in-trade, time-of-day in the state.

## 3. Market simulation / generative LOB models

- **LOB-Bench** — Oxford, [arXiv:2502.09172]. Benchmark for generative LOB simulators (distributional fidelity + responsiveness to interacting agent).
- **TRADES / DeepMarket** — [arXiv:2502.07071]. Diffusion LOB world model, open source; most accessible stack.
- **Painting the Market** [arXiv:2509.05107] (SOTA on LOB-Bench); **DiffLOB** [arXiv:2602.03776] (counterfactuals); **TradeFM** [arXiv:2602.23784]. 2026 = year of LOB world models. Near-term use: stress-testing + impact/slippage estimation, not signal discovery.
- **Adversarial synthetic training**: Bayesian Robust Trading [arXiv:2601.17008]; History Is Not Enough [arXiv:2601.10143] — train/validate on adversarially-augmented synthetic data to fight overfitting. Directly usable.
- **Towards Causal Market Simulators** [arXiv:2511.04469] — watch item.

## 4. Intraday momentum, ORB, gaps, time-of-day

- **Market Intraday Momentum** — Gao, Han, Li, Zhou [JFE 2018 / SSRN 2440866] (landmark): first half-hour predicts last half-hour. BUT:
- **Understanding Intraday Momentum Strategies** — Rosa [JFM 2022]: **the effect disappears (not decays) out-of-sample => data mining.** Critical warning.
- **Beat the Market (SPY intraday momentum)** — Zarattini, Aziz, Barbon [SSRN 4824172]: noise-area breakout, vol-sized, VWAP trail, EOD flat. 2007-2024: Sharpe 1.33 net (their costs). [QuantConnect replication](https://www.quantconnect.com/forum/discussion/17091/): fees ate 16.7% of returns, near-zero alpha, negative IR. [Quantitativo ES/NQ](https://www.quantitativo.com/p/intraday-momentum-for-es-and-nq): Sharpe 0.91, **flat 2010-2017**, 1.25-1.67 only after re-tuning. Edge is real-ish but regime-dependent and parameter-sensitive.
- **A Profitable Day Trading Strategy For The U.S. Equity Market** — Zarattini, Barbon, Aziz [SSRN 4729284, rev Apr 2025]: 5-min ORB on 7,000+ stocks 2016-2023 **restricted to "Stocks in Play" (RVOL >= ~2x, news-driven)**: Sharpe 2.81 claimed net. Unfiltered ORB does NOT work — **the relative-volume filter IS the edge.** Caveats: SSRN, authors sell education, shorting halted/HTB names harder live.
- **Can Day Trading Really Be Profitable?** — Zarattini, Aziz: 5-min ORB QQQ/TQQQ 2016-2023. **QuanTip (Feb 2026)**: fast alphas as execution overlays for slower strategies — low-risk way to harvest intraday signal.
- **Structural Limits of OHLCV-Based Intraday Signals in MNQ** — Mesfin [arXiv:2605.04004] (key negative result): 947 days 5-min MNQ, 14 signal families (ORB, gaps, volume, liquidity grabs, news), strict criteria (walk-forward, t>=2, >=30 trades, net 2-pt costs). **Zero signals pass.** Gross edge 0.07-1.50 pts/trade — below costs. On index futures with bar data, OHLCV-only intraday signals don't clear costs. Single-name stocks-in-play is where residual edge lives.
- **Gaps**: Akbas et al. [JFE 2022] overnight/daytime "tug-of-war"; [arXiv:2507.04481] overnight news explains overnight returns; QuantifiedStrategies: SPY gap-downs reverse ~52% vs ~35% gap-ups; small gaps fill, large news gaps continue. **Gap classification (news large gap -> continuation; noise gap -> fade) is supported; unconditional gap-fade is not.**
- **Time-of-day**: U-shaped volume/vol robust ([Chapman 2025](https://digitalcommons.chapman.edu/business_articles/176/)). Trade first/last 60-90 min; midday structurally low-signal.

## 5. Features, horizons, cost-aware evaluation

- **Expected Returns on ML Strategies** — Azevedo, Hoegner, Velikov [SSRN 4702406]: net of costs+decay, ML anomaly strategies remain profitable but with **57% cumulative haircut**. Budget >=50% haircut gross->net.
- **ML Bitcoin Trading Under Transaction Costs** [arXiv:2606.00060]: all models positive gross; **naive sign-trading dies at 10bps**. **Cost-aware execution filter (trade only when |forecast| > cost threshold) restores profitability.** The single most transferable engineering pattern.
- **Forecasting Intraday Volume** — Cucuringu, Li, Zhang [arXiv:2505.08180]: intraday volume highly predictable; feeds "in play" detection + VWAP execution. **Volume/RVOL prediction is a more reliable ML target than returns.**
- **Volatility Forecasting w/ Intraday Commonality** [arXiv:2202.08962]: NNs beat HAR for intraday RV via cross-stock commonality. Vol forecasts = sizing + regime filters.
- **Impact theory 2026**: Unified Theory of Order Flow/Impact/Vol [arXiv:2601.23172]; Concave Price Impact [arXiv:2601.03215]. Small orders pay concave impact in thin names.
- **Horizon summary**: documented edge at (a) tick-to-seconds from order flow, (b) session-scale conditional effects (ORB on high-RVOL names, close flows, news gaps). **Minutes-to-hours middle on bar data alone is weakest.**

## 6. LLM/news-driven

- **Lopez-Lira & Tang** [arXiv:2304.07619]: LLM headline sentiment predicts next-day returns OOS, but **Sharpe decayed 6.54 (2021) -> 1.22 (2024)** — textbook crowding. Edge now needs speed or non-obvious sources.
- **Agentic Trading audit** [arXiv:2605.19337]: 77 studies; 1 documented transaction costs; 1 survivorship; none reproducible. License to ignore LLM-agent backtest claims. **TradeTrap** [arXiv:2512.02261]: LLM agents unreliable under adversarial inputs; pretrained large-cap/tech bias.
- **Re(Visiting) TSFMs in Finance** [arXiv:2511.18578]: zero-shot/fine-tuned generic foundation models fail on returns; only from-scratch financial training works. Skip Chronos/TimesFM plug-and-play.

## 7. Negative results consolidated

1. Rosa: flagship intraday momentum vanished OOS.
2. Mesfin: 14/14 OHLCV signal families fail on MNQ net of costs.
3. Agentic Trading audit: LLM-agent lit unreproducible.
4. TLOB: LOB predictability declining; FI-2010 too easy.
5. Briola: LOB accuracy != profit.
6. TSFMs fail zero-shot on returns.
7. Lopez-Lira decay ~5x in 3 years.
8. Zarattini replications shrink under realistic costs; flat multi-year stretches.

## SYNTHESIS — actionable ideas

1. **Trade the "Stocks in Play" universe, not the index.** RVOL>=2 + news/gap filter is the highest-value component. ML's most reliable role = predicting volume/vol (which names will be in play), not direction.
2. **Vol-scaled opening-range/noise-band breakouts, EOD flat.** ATR stops, vol-targeted sizing, VWAP trail. Expect Sharpe ~0.9-1.3 net on indices, better on in-play names, multi-year flat regimes.
3. **Make the trading rule cost-aware**: act only when predicted move > k x (spread+fees+impact).
4. **Order-flow features, not raw prices** (OFI, queue imbalance, signed volume, cross-asset flow). Horizon seconds-to-minutes; use for timing/execution.
5. **Exploit the clock**: first 60-90 min + last 30-60; stand down midday. Condition gap trades on gap type.
6. **RL only for execution/sizing, ensembled** (MacroHFT regime pattern; FinRL ensemble result).
7. **Validate on synthetic/adversarial markets** (TRADES/DeepMarket, LOB-Bench).
8. **Evaluate trades not labels**: walk-forward, t>=2, >=30 trades, net of realistic costs, multi-year stability, ~50-60% haircut assumption.

## Failure modes

1. Costs/turnover destroy short-horizon gross alpha (gross/trade below spread+fees at bar frequency).
2. Data mining — anomalies disappear OOS; parameter-sensitivity is the signature.
3. Benchmark/simulator delusion (FI-2010; non-reactive backtests; accuracy != round-trip P&L).
4. Alpha crowding/decay — assume any published edge decays from publication date.
5. Regime dependence without regime awareness — build explicit vol/regime gates; expect long flat stretches.
