# LLM Trading Agent Landscape — Mid-2026 Survey
(Research agent output, 2026-07-12. Verbatim.)

## 1. Named Systems & Papers

### TradingAgents (Xiao, Sun, Luo, Wang — UCLA/MIT)
- **Paper/repo:** [arXiv:2412.20138](https://arxiv.org/abs/2412.20138) (v7 by 2026), [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents)
- **Architecture:** Simulates a trading-firm org chart. Analyst team (fundamentals / sentiment / news / technical) → Bull-vs-Bear researcher **debate** → Trader synthesizes → Risk-management team → Portfolio Manager approves. LangGraph-style pipeline; v0.3.x supports OpenAI/Claude/Gemini/Grok/DeepSeek/Qwen/Ollama, data from Alpha Vantage, yfinance, Reddit, StockTwits, FRED, Polymarket.
- **Claimed results:** Beats baselines on cumulative return, Sharpe, max drawdown; reported Sharpe ratios in the 5–8 range.
- **Credibility: weak.** Backtest is ~3 months (Jan 1–Mar 29, 2024) on a handful of mega-caps (AAPL, GOOGL, AMZN). Sharpe 5–8 is a statistical anomaly the authors themselves flag; never deployed live; LLM non-determinism means backtests aren't reproducible (repo says so). The famous 92k-star repo is a scaffold, not a validated strategy ([analysis](https://beginnersinai.org/tradingagents-explained/)).

### FinMem (Yu et al., AAAI-SS / IEEE)
- **Paper:** [arXiv:2311.13743](https://arxiv.org/abs/2311.13743); [repo](https://github.com/pipiku915/FinMem-LLM-StockTrading)
- **Architecture:** Single agent, three modules: Profiling (risk character), **layered memory** (working memory + short/mid/long-term with decay rates), Decision-making. Memory ranked by recency/relevance/importance.
- **Claimed:** Beats DRL and rule baselines on single tickers (TSLA, NFLX, COIN, etc.).
- **Credibility: now essentially refuted.** Test window (2021–2023) sits inside GPT-4's pretraining. [Profit Mirage (arXiv:2510.07920)](https://arxiv.org/abs/2510.07920) found **FinMem had the most severe post-cutoff degradation of all frameworks tested** — i.e., it was reciting memorized history. [FINSABER](https://arxiv.org/html/2505.07078v3) shows it loses to buy-and-hold over long horizons.

### FinAgent (Zhang et al., KDD 2024)
- **Paper:** [arXiv:2402.18485](https://arxiv.org/abs/2402.18485)
- **Architecture:** Multimodal (numeric + text + **K-line chart images**), market-intelligence module, dual-level reflection (immediate + trajectory), diversified memory retrieval, tool augmentation with expert-guidance injection.
- **Claimed:** +36% average profit over 9 SOTA baselines across 6 datasets (stocks + crypto); 92.27% return on one asset.
- **Credibility: weak.** Single-asset tasks, in-cutoff backtests, official code never usably released (GitHub "FinAgent" repos are mostly unrelated projects). FINSABER re-evaluation: advantage disappears under wider universe/longer horizon.

### FinRobot (AI4Finance Foundation)
- **Paper/repo:** [arXiv:2405.14767](https://arxiv.org/abs/2405.14767), [AI4Finance-Foundation/FinRobot](https://github.com/AI4Finance-Foundation/FinRobot)
- **Architecture:** 4-layer platform (Agents → Financial CoT algorithms → LLMOps/DataOps → multi-source foundation models). Notably **separates deterministic financial computation (DCF, WACC, comps in pure Python) from LLM narration**.
- **Reality:** It's an analyst workbench (equity research reports, document analysis, forecasting demos), not a validated trading system. That deterministic-compute/LLM-narration split is its most stealable idea.

### TradingGPT (Li et al., 2023)
- **Paper:** [arXiv:2309.03736](https://arxiv.org/abs/2309.03736). Precursor to FinMem: 3-layer memory with decay + inter-agent debate. Mostly a framework/position paper, minimal evaluation. Historically important, not something to build on.

### StockAgent (2024)
- **Paper:** [arXiv:2407.18957](https://arxiv.org/abs/2407.18957). **Not an alpha system** — a market *simulator* where many LLM investor agents trade against each other to study emergent behavior (GPT vs Gemini agents show different trading personalities). Explicitly designed to avoid test-set leakage. Useful as a sandbox, irrelevant for making money.

### Alpha-GPT / QuantAgent (the "LLM as factor miner" lane)
- **Alpha-GPT** ([arXiv:2308.00016](https://arxiv.org/abs/2308.00016); Alpha-GPT 2.0 [arXiv:2402.09746](https://ideas.repec.org/p/arx/papers/2402.09746.html); EMNLP 2025 demo): human-in-the-loop — quant describes an idea in natural language, LLM emits symbolic alpha expressions, a real backtest engine scores them. Claimed top-10 of 41,000 teams in WorldQuant's IQC.
- **QuantAgent** ([arXiv:2402.03755](https://arxiv.org/abs/2402.03755)): inner loop (refine against knowledge base) + outer loop (test signals in market, write lessons back), self-improving signal miner.
- **Credibility: structurally better** than autonomous-trader papers, because the LLM output is a *factor/program* that can be validated point-in-time by deterministic code — leakage can't fake a factor's future IC. Descendants in 2026: **QuantaAlpha** ([arXiv:2602.07085](https://arxiv.org/html/2602.07085v1), evolutionary alpha mining), **AlphaCrafter** ([arXiv:2605.05580](https://arxiv.org/pdf/2605.05580)), **AlphaForgeBench** ([arXiv:2602.18481](https://arxiv.org/html/2602.18481v2)).

### Newer (late 2025–2026)
- **HedgeAgents** ([arXiv:2502.13165](https://arxiv.org/pdf/2502.13165)) — balance-aware multi-agent with hedging operations.
- **FactFin** ([arXiv:2510.07920](https://arxiv.org/abs/2510.07920)) — from the Profit Mirage authors: strategy-code generation + RAG + MCTS + **counterfactual simulator** to force causal reasoning over memorization; best out-of-sample generalization among tested systems.
- **"Trade in Minutes!"** ([arXiv:2510.04787](https://arxiv.org/pdf/2510.04787)) — rationality-driven agentic system for minute-level quant trading.
- **Toward Expert Investment Teams** ([arXiv:2602.23330](https://arxiv.org/abs/2602.23330), Feb 2026) — fine-grained task decomposition, **leakage-controlled backtesting** on Japanese stocks (note: leakage control is now a selling point, an implicit indictment of the 2024 wave).
- **Anonymization-first / "Blindfolded LLMs"** ([arXiv:2603.17692](https://arxiv.org/html/2603.17692v1), ICLR 2026 FinAI WS) and **"Summoning the Oracle to Slay It"** ([arXiv:2605.24564](https://arxiv.org/pdf/2605.24564)) — de-biasing techniques (ticker anonymization, oracle-probing).
- **Surveys:** [arXiv:2408.06361](https://arxiv.org/pdf/2408.06361) (LLM agents in trading), **Agentic Trading** ([arXiv:2605.19337](https://arxiv.org/abs/2605.19337), Mar 2026, 77-study audit — see §2), [PortBench](https://arxiv.org/pdf/2605.27887) (correlation-aware portfolio benchmark), [BacktestBench](https://arxiv.org/pdf/2605.17937).

---

## 2. Critiques & Negative Results (the most important section)

- **Profit Mirage** ([arXiv:2510.07920](https://arxiv.org/abs/2510.07920)): tested five SOTA agent frameworks (FinMem, FinAgent, QuantAgent, …) with GPT-4o (cutoff Oct 2023). **Once the test window crosses the knowledge cutoff, Sharpe decays 51–62% and total return decays 50–72%.** FinMem degraded worst; tool-using agents (FinAgent, QuantAgent) slightly more resilient. Conclusion: the dazzling backtests are largely memorization, not forecasting. Introduces FinLake-Bench (leakage-robust).
- **FINSABER** ([arXiv:2505.07078](https://arxiv.org/html/2505.07078v3), "Can LLM-based Financial Investing Strategies Outperform the Market in Long Run?"): re-ran FinMem/FinAgent over **two decades, 100+ symbols**, controlling survivorship/data-snooping/selection bias. **Buy-and-hold significantly beats both; no statistically significant alpha (all p > 0.34)**; LLM strategies lag in bull markets and lose big in bear markets (no trend detection or risk control).
- **StockBench** ([arXiv:2510.02209](https://arxiv.org/abs/2510.02209)): contamination-free multi-month 2025 trading windows; GPT-5, Claude-4-Sonnet, Qwen3, Kimi-K2, GLM-4.5, DeepSeek — **most fail to beat buy-and-hold**; strong financial-QA scores don't transfer to trading.
- **Lookahead-bias measurement:** Gao/Jiang/Yan, "A Test of Lookahead Bias in LLM Forecasts" ([arXiv:2512.23847](https://arxiv.org/html/2512.23847) / [SSRN 5985277](https://www.ssrn.com/abstract=5985277)) — introduces Lookahead Propensity (pretraining-data detection): part of LLMs' apparent predictive power is memorization; magnitude is task-specific. Related: [arXiv:2309.17322](https://arxiv.org/pdf/2309.17322) (GPT sentiment lookahead), a standardized point-in-time leakage benchmark ([arXiv:2601.13770](https://arxiv.org/pdf/2601.13770)), Liang 2026 on look-ahead bias in LLM financial forecasts.
- **Field-wide audit — Agentic Trading survey** ([arXiv:2605.19337](https://arxiv.org/abs/2605.19337), 77 studies through Mar 2026): only **19/77** report actions + closed-loop evaluation; only **2** have extractable time-consistent split protocols; only **1** includes transaction costs; only **1** handles survivorship; **0** achieve full reproducibility. Median test period across papers ≈ 1.3 years. In short: the academic evidence base is almost entirely non-credible by quant standards.
- **Practitioner-side:** Protos: ["LLM crypto trading contest finds LLMs can't trade crypto"](https://protos.com/llm-crypto-trading-contest-finds-llms-cant-trade-crypto/) — Alpha Arena PnL "dominated by trading costs" from overtrading, 25–30% win rates across all models. The Polymarket-bot debunk ([Medium, Apr 2026](https://fglancszpigel.medium.com/debunking-the-polymarket-dream-d67ba3922e4b)): above-random *forecasting* accuracy earns **negative** returns (late arrival, bad prices), while near-random forecasters with good execution profit — **the edge is execution engineering, not prediction**.

---

## 3. Live / Real-Money Evidence

- **Alpha Arena (nof1.ai) Season 1** — the flagship real-money test. Oct 18–Nov 3, 2025: six models, $10k real capital each, autonomous crypto perp trading on Hyperliquid. Final: **Qwen3 Max +22.3%, DeepSeek V3.1 +4.9%; Claude 4.5 Sonnet −30.8%, Grok 4 −45.3%, Gemini 2.5 Pro −56.7%, GPT-5 −62.7%** ([RootData](https://www.rootdata.com/news/412456), [datawallet](https://www.datawallet.com/crypto/alpha-arena-nof1-ai-explained)). All win rates 25–30%; fees up to $1,654/account; organizer Jay Azhang admitted the setup was deliberately hostile (raw numeric time series, constrained actions). **Season 1.5** (Nov–Dec 2025): a "mystery model" (widely reported as Grok 4.20) won with +12.11% over ~2 weeks. Read: 2 of 6 profitable over 17 days in a volatile market is indistinguishable from luck; the robust finding is *overtrading + fee bleed*.
- **LiveTradeBench** ([arXiv:2511.03628](https://arxiv.org/abs/2511.03628)): 50 days live paper-trading, US stocks + Polymarket, **21 LLMs**. LMArena rank does not predict trading outcome; models show persistent "personalities" (risk appetites).
- **Agent Market Arena** ([arXiv:2510.11695](https://arxiv.org/abs/2510.11695), WWW 2026): lifelong live benchmark (BTC, ETH, TSLA, BMRN) comparing agent *architectures* across backbones. Findings: **architecture matters more than model choice**; some agents beat buy-and-hold in short live windows (e.g., InvestorAgent Sharpe 6.47 on TSLA over weeks) — but windows are weeks long, so treat as anecdote.
- **DeepFund** ([arXiv:2503.18313](https://arxiv.org/html/2503.18313), NeurIPS 2025; [repo](https://github.com/HKUSTDial/DeepFund)): live arena for LLM fund management — **even SOTA models lose money in real-time fund management**.
- **Retail anecdotes:** 3-month GPT-4o + Perplexity + Alpaca agent blogs ([example](https://laurentiu-raducu.medium.com/i-created-an-ai-trading-agent-heres-what-it-did-after-one-month-3d6c54c68445)), an 8-month 5-LLM $100k paper-money run (Grok best) ([aitradearena](https://www.aitradearena.com/research/we-ran-llms-for-8-months)) — all paper trading, none statistically significant.
- **Bottom line:** As of mid-2026 there is **no documented case of an LLM trading agent producing sustained, statistically significant live alpha.** Every credible live evaluation (Alpha Arena, LiveTradeBench, DeepFund, StockBench) shows dispersion around zero minus costs.

---

## 4. Where LLMs Genuinely Help in a Trading Stack

**Strong evidence:**
1. **News/headline sentiment → short-horizon drift.** Lopez-Lira & Tang, "Can ChatGPT Forecast Stock Price Movements?" ([arXiv:2304.07619](https://arxiv.org/abs/2304.07619)) — deliberately post-cutoff sample; ChatGPT headline scores predict next-day returns, subsuming traditional sentiment methods; **strongest for small caps and negative news**, GPT-4 predicts post-news drift. Caveats: lookahead studies show part of such power is memorization when in-cutoff, and net-of-cost profitability concentrates in small/illiquid names — exactly where a retail day-trader operates, incidentally.
2. **Signal extraction as *features*, not decisions.** FinRL-DeepSeek ([arXiv:2502.07393](https://arxiv.org/pdf/2502.07393), [repo](https://github.com/benstaf/FinRL_DeepSeek)): LLM-generated risk/recommendation scores from news injected into an RL trader improved risk-sensitive performance. The FinRL/FinAI contests (2023–2025) institutionalized this "LLM-engineered signals" pattern.
3. **Filing and catalyst analysis.** LLMs are demonstrably good at extraction/classification over 10-K/S-1/424B/8-K ([10-K framework arXiv:2409.17581](https://arxiv.org/html/2409.17581v1), [IntuitionLabs overview](https://intuitionlabs.ai/articles/llm-financial-document-analysis)). Dilution risk (ATMs, warrants, cash runway from S-1/424B) is currently served by semi-manual products (DilutionTracker, DilutionWatch) — an LLM pipeline can replicate the classification at scale. No leakage problem: extraction, not prediction, and the "label" is in the document.
4. **Earnings-call tone/guidance parsing.** Production use is real: J.P. Morgan runs proprietary LLM sentiment models over calls/Fed language; academic work finds transcript-sentiment alpha beyond standard factors. Hedge funds use LLMs as *analyst leverage*, not as order-routers.
5. **Alpha/program synthesis (offline).** Alpha-GPT/QuantAgent/QuantaAlpha lane: LLM writes candidate factors/strategy code, a deterministic point-in-time backtester keeps score. Leakage-resistant by construction.

**Where they don't help:**
- **Direct price prediction / entry-exit timing from numeric series** — every leakage-controlled test says no (FINSABER, StockBench, Profit Mirage, Alpha Arena). LLMs handle numeric time series poorly and their "predictions" in-cutoff are memory.
- **Position sizing / risk management** — Alpha Arena models used 12–17x leverage with 30% win rates; FINSABER shows no adaptive risk control.
- **Execution** — latency and cost per LLM call are disqualifying for intraday microstructure; the Polymarket study shows execution is where the actual edge lives, and it's deterministic engineering.

---

## 5. Open-Source Repos Worth Reusing

| Repo | Maturity | License | What to lift |
|---|---|---|---|
| [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) | 92.4k★, v0.3.1 (Jul 2026), active, Docker, CI | Apache-2.0 | Data connectors (Alpha Vantage, yfinance, Reddit/StockTwits, FRED), multi-provider LLM abstraction (incl. Ollama/local), analyst-report prompt patterns. **Do not lift** the debate-decides-trades loop as an alpha source. |
| [AI4Finance/FinRL](https://github.com/AI4Finance-Foundation/FinRL) (+FinRL-Trading/FinRL-X) | 15.6k★, active, contests | MIT (trademark on name) | Backtest env scaffolding, DRL baselines to benchmark against; FinRL-X for production orientation. Research-grade; expect data-pipeline jank. |
| [benstaf/FinRL_DeepSeek](https://github.com/benstaf/FinRL_DeepSeek) | contest-grade | open | The **LLM-news-signal → feature → RL/rule trader** pattern — closest template to the recommended architecture. |
| [AI4Finance/FinRobot](https://github.com/AI4Finance-Foundation/FinRobot) | active | open (Apache-style) | Filing/report-analysis agents, deterministic-compute + LLM-narration separation. |
| [pipiku915/FinMem-LLM-StockTrading](https://github.com/pipiku915/FinMem-LLM-StockTrading) | research code | open | Layered-memory implementation if you want agent memory; strategy itself is discredited. |
| [HKUSTDial/DeepFund](https://github.com/HKUSTDial/DeepFund), [StockBench](https://stockbench.github.io/), LiveTradeBench | eval harnesses | open | **Contamination-free evaluation plumbing** — use these to test anything you build instead of writing your own leaky backtest. |
| FinAgent (KDD) | official code effectively unreleased | — | Nothing; same-named repos are unrelated. |
| [AI4Finance/FinGPT](https://github.com/ai4finance-foundation) | active | open | Fine-tuned financial sentiment models if you want cheap local scoring instead of API calls. |

---

## Verdict — for a one-engineer retail day-trading bot

**The one-sentence read:** LLM *autonomous traders* are hype (leakage-inflated backtests, negative live evidence); LLM *information-extraction components* inside a deterministic trading stack are real and cheap to build.

**Build (high expected value):**
1. **Catalyst/news classifier.** LLM tags each headline/PR per ticker: catalyst type (earnings beat/miss, FDA, offering, guidance, halt-resume), direction, magnitude, novelty. Evidence base: Lopez-Lira drift effect is strongest exactly in your universe (small caps, negative news). Output = structured features; the *rules* that trade them stay deterministic and backtestable point-in-time. Cost: pennies per day with a small model (FinGPT/local Qwen for bulk, frontier model for ambiguous cases).
2. **Filing/dilution analyzer.** LLM extraction over S-1/424B/8-K/10-Q: ATM capacity, warrant overhang, cash runway, shelf status → a "dilution risk score" per gapper. This is DilutionTracker-as-a-pipeline; zero lookahead risk; directly relevant to day-trading small-cap gappers (fade-the-offering setups).
3. **Offline strategy/factor generation** (Alpha-GPT pattern): LLM proposes variants, your own leak-proof backtester (walk-forward, real costs, post-cutoff windows only) is the sole judge. Also: LLM as trade-journal summarizer/regime commentator for the human.

**Skip (negative expected value):**
1. **Multi-agent analyst/debate systems that decide trades** (TradingAgents-style). Every leakage-controlled study shows 50–72% performance evaporation past the cutoff; the field's own survey found 1/77 papers modeled transaction costs; live arenas show fee-bleed and coin-flip win rates. You'd pay latency (seconds–minutes) and token costs for decisions worse than a rules engine.
2. **LLM price/timing prediction and LLM position sizing** — no credible evidence, strong counter-evidence.
3. **Trusting any published LLM-agent Sharpe** unless the test window is post-knowledge-cutoff, costs are included, and the universe isn't cherry-picked — as of mid-2026 that filter eliminates nearly the entire literature.

**Architecture that follows:** deterministic scanner/execution/risk core (this is where the edge and the safety live) + LLM sidecars that convert unstructured text (news, filings, transcripts) into features the core consumes. Validate any strategy on StockBench/DeepFund-style contamination-free harnesses before risking a dollar. That is the only configuration the 2026 evidence supports.
