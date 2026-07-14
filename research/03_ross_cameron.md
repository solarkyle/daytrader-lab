# Technical Dossier: Ross Cameron / Warrior Trading Small-Cap Momentum
(Research agent output, 2026-07-12. Verbatim, lightly compressed.)

## 1. THE PLAYBOOK, MECHANICALLY

### 1.1 Stock selection — the "5 Pillars" scanner
| Pillar | Threshold |
|---|---|
| **Price** | $1.00-$20.00 (sweet spot $2-$10; $5-$10 ideal for whole/half-dollar psychology) |
| **% change** | Gap scanner: >=4-5% premarket gap; core momentum trades require stock **already up >=10% on day** |
| **Float** | <50M to appear on scan; **<20M preferred, <10M prioritized** |
| **Relative volume** | **>=5x RVOL** (vs 30/60-day avg at that time of day); intraday HOD scanner >=3x |
| **News catalyst** | Required — earnings, FDA, contract, PR. No catalyst = skip. Volume floor ~100-200K sh premarket |
Sources: TradingView "5 Pillars Filter", useThinkScript recreation, github Jayanth7416/ross-cameron-stock-scanner, warriortrading.com/day-trading-scanners.

### 1.2 The setups
**Gap-and-Go** (9:30-10:00 only): scan gappers >=4%, confirm catalyst, mark premarket high (PMH) + premarket flag highs. Entry A: break of PMH after open. Entry B: 1-min ORB — buy break of first 1-min candle high, stop at its low. Stop 10c typical, max ~20c; targets 20-30c typical, 40-50c strong (2:1). Trend-hold exit: first 1-min candle to close red / new low. Claims "works 75-80%" on best-selected gappers (curated, untestable — marketing until backtested).

**Micro pullback / first pullback / bull flag** (bread-and-butter): context = up >10% on day, RVOL>=5x, front side near HOD, 1-min chart. Pattern: strong green candle(s) -> 1-3 candle shallow pause w/ tapering volume -> entry on break of first candle high after pullback ("first candle to make a new high" = universal trigger). Whole-number confirmation under round numbers. Stop just under pullback low. First target 10-15c scalp; sell 1/2-2/3, stop to breakeven, trail (exit on 1-min red close or extension). 5-min bull flags mid-morning, stop under flag low.

**VWAP setups**: above VWAP = longs only; below = no longs (hard filter). VWAP pullback/dip buy (hold at VWAP, first new-high candle, stop below VWAP); VWAP reclaim / red-to-green (cross above prior close = Setup 6 in curriculum).

**Halt resumption**: continuation halt (halted up, high volume, catalyst, heavy bids in halt auction) — hold/add only if first prints after resume above halt price. Exhaustion halt (3rd+ halt, declining volume) — sell into resume; canonical DWAC Oct 2021: halts 1-3 resumed higher, halt 4 reversed. Halt down: exit immediately on resume.

**Level 2** (discretionary, mostly unbacktestable): big bid support, thin ask, no large seller on offer. Proxy with spread + quote-imbalance filters.

### 1.3 Risk rules
- Risk per trade = fixed $ ("R"); shares = $risk / (entry - stop). Stops structural.
- Target >=2:1, but in practice scalps 10-15c first targets; runners pay for the ratio.
- Max daily loss hard-coded at broker; red streaks -> cut max loss to 1/2-1/4 or one trade/day ("Trader Rehab").
- Scaling: sell 1/2 at first target, stop -> breakeven, trail. "Cushion": largest size only when green on day.
- Published stats: **win rate ~65-70%, avg winner ~4 min, avg loser 7-12 min** — inverted hold-time ratio; real edge = high win rate on tiny scalps + occasional runners, NOT clean 2:1.
- Time: virtually all 9:30-11:30, best 9:30-10:30. 1-min, 5-min, 10-sec charts.

## 2. MICROSTRUCTURE THE BACKTEST MUST MODEL

- **LULD halts** (Nasdaq LULD FAQ; SEC DERA white paper): these are Tier 2 stocks. Bands off 5-min mean reference: **10%** >=$3.00, **20%** $0.75-$3.00, lesser of 75%/$0.15 below $0.75. **Bands double 9:30-9:45 and 3:35-4:00.** Limit state 15s -> 5-min halt, reopen by auction, auto-extend in 5-min increments. Must simulate inability to exit during halts + reopen-auction gaps. Post-halt vol elevated ~2h. Magnet effect: price accelerates toward band.
- **SSR (Reg SHO 201)**: triggers on -10% vs prior close during RTH; shorts only above NBB rest of day + next day. Model as uptick-only fills, fill_prob < 1. Day-1 gappers usually not SSR at open; day 2 after -10% day it is.
- **Spreads/slippage**: 1-5c routine, 10-50c+ in spikes/post-halt. Public short-side backtest that survived live validation assumed **1% slippage entry/exit, 2% on stops** (Stonks Capital) — floor for 1-min-bar backtests. Better: next-bar open +/- half-spread w/ participation cap (<=1-5% bar volume).
- **PDT**: REPLACED effective 2026-06-04 (FINRA 26-10), broker phase-in to Oct 2027. For historical backtests it constrained small accounts; going forward not a constraint; plausibly increases retail flow into gappers.
- **Shorting costs**: day-1 gappers almost always HTB. Locate fees 0.5-5% of position value/day on hot low-floats; annualized borrow on squeezes 100-1000%+. Model: probabilistic locate availability NEGATIVELY correlated with fade quality; buy-in risk; per-trade locate fee >=1% notional on <10M floats (or $0.01/sh).
- **Premarket**: 4:00-9:30, limit-only, no LULD (news halts only), thin books, PMH manipulable, SSR can't trigger premarket. Need premarket trade data — entries reference PMH, RVOL is time-of-day-relative.
- **Dilution/offering risk**: most sub-$150M-cap gappers have live ATM/S-3 shelf; offerings cluster after >50% spikes; shorts watch EDGAR for 424B5/8-K after runs. Long fat left tail (ATM selling caps squeezes; overnight offerings gap day-2 down 20-40%). Flag shelf/ATM tickers; never hold overnight.

## 3. EVIDENCE

### 3.1 Cameron's own results
- Claim: $583.15 (Jan 2017) -> $18.81M cumulative through Dec 2025; quarterly P&L reviewed by independent CPA; $583->$1M leg reviewed by SingerLewak. Audit covers HIS statements only — not replicability, not students.
- Caveats: (i) audience reflexivity — chat room + YouTube following plausibly creates the follow-through he trades (unbacktestable, unreplicable); (ii) inverted hold-time stats show "2:1" is aspirational; (iii) survivorship — 1-in-N winner marketing to the N.
- **FTC April 2022: Warrior Trading + Cameron paid $3M consumer redress**; FTC found "the vast majority of customers actually lost money trading." Closest thing to an audit of student outcomes; damning.

### 3.2 Academic day-trader profitability
- **Barber, Lee, Liu, Odean (Taiwan 1992-2006)**: <1% of day traders predictably profitable net of fees; ~80%+ lose in any year. Companion: losers don't learn, keep trading.
- **Chague, De-Losso, Giovannetti (Brazil futures 2013-2015)** "Day Trading for a Living?": of individuals persisting >300 sessions, **97% lost money; 1.1% out-earned minimum wage; 0.5% out-earned bank-teller salary** [SSRN 3423101].

### 3.3 The asset class (low-float gappers)
- Pumps: Frieder & Zittrain "Spam Works" — peak-tout buyers lose ~5.4% in 2 days pre-costs. Renault: same for social-promoted microcaps. Leuz et al.: large losses in pump-and-dumps.
- **Gap-fade stats (SmallCapLab, 2,999 gappers, ~946 days, ~4yr)**:
  - >=30% premarket spikers: avg PMH +71.5% but open only +12.9% — **~84.5% of premarket gain retraced by open**; 22% open red.
  - Day-1 **fade rates (close<open) ~60-75%** by bucket; $5-$10 and sub-$0.50 fade hardest (~75%); PM volume >=5M sh fades 71.5% vs 56.2% quiet; **50% of gappers collapse >=20% from HOD**; 100-150% gap bucket avg 32% HOD-to-close drop.
  - TradeTheMatrix 2018-19: ~70% decent fade by EOD, ~75% close below open, ~10% reclaim HOD after strong backside.
- Halt literature: continuation > reversal after early limit events; exhaustion after repeated halts; post-halt vol elevated ~2h.

## 4. KNOWN ALGORITHMIC REPLICATIONS

- **Short side = the side with published positive results.** [Stonks Capital "Science of Shorting"]: gaps >50% w/ >$200K PM dollar vol, 2008-2025, n=3,636. Baseline "OPB" (short open, cover close, stop) profitable after modeled costs ($0.01/sh borrow, 1% slip, 2% stop slip); **even randomly-timed intraday shorts with wide stops were profitable — the day-1 fade edge is structural, not timing alpha.** Live killers conceded: locates + halts.
- SmallCapLab sells the same conclusion as data.
- Discretionary short playbooks semi-quantified: Kris Verma (mcap<$100-200M, inst ownership<40%, avoid 20-40% gaps as too small, edge decays after 12:00); "first red day" multi-day-runner shorts.
- **Long side — thin and mostly negative.** No credible public backtest of Warrior-style long momentum with positive after-cost expectancy at scale. Index gap studies show no reliable edge in liquid products — the anomaly is specific to low-float junk. **The asymmetry is informative: people who code this up publish shorts, not longs.**

## 5. WHAT EDGE REMAINS IN 2026

- PDT elimination (2026-06-04) -> more small-account retail chasing gappers -> fatter squeezes AND fatter fades: better for disciplined short-fade + liquidity-providing entries, worse for naive breakout-chasing longs.
- Gapper supply machine intact (reverse-split shells, biotech/AI/crypto catalysts). SmallCapLab fade rates have NOT decayed materially.
- Harder since 2017-2021: locates pricier/rationed (locate desks capture the edge), more halt-heavy tapes, more systematic open-fade shorts, issuers sell into spikes faster. 2020-2021 was a regime outlier for longs; report separately.
- Cameron's own P&L growth flattened after 2020-2021.

## (a) PSEUDO-CODE SPECS

```
UNIVERSE (09:15 ET daily):
  prev_close in [$1, $20]                 # core $2-$10
  gap_pm = pm_last/prev_close - 1 >= 0.10 # Gap&Go can relax to 0.04
  float <= 20e6                           # variant <=10e6
  rvol >= 5.0                             # vs 20-day avg at same time-of-day
  pm_volume >= 200K sh AND pm_dollar_vol >= $200K
  has_catalyst = headline within 24h      # binary; test with/without
  NOT active_ATM_or_shelf (longs)         # dilution filter
  exclude reverse split within 5d (toggle)
  rank by gap_pm * rvol, top 3-5/day
```

**S1 — LONG gap-and-go / first-pullback**
```
09:30-10:30 only, 1-min bars + premarket:
  ORB: if bar[1] closes green: buy stop max(bar[1].high, PMH)+$0.01
  MICRO-PULLBACK: within 2% of HOD, up>=10%, above VWAP;
    1-3 bars lower highs + declining vol, retrace<=38% of leg, low>VWAP
    entry: buy stop first_pullback_bar.high+$0.01
  stop: pullback_low-$0.02 (ORB: bar[1].low); skip if stop_dist>5% price
  size: shares = R/stop_dist, R=0.5-1% equity; <=1% PM volume, <=5% 1-min bar vol
  exits: 1/2 at +2*stop_dist (or +$0.15); stop->BE; trail: first 1-min close < prior low, VWAP loss, 11:30 flat
  halts while long -> exit at reopen auction price
  kill switch: -2R/day
  fills: trigger + half-spread + 0.3-1.0% adverse; stops at stop -1-2%
```

**S2 — SHORT day-1 gap fade (quant-consensus edge)**
```
gap_pm >= 0.50, price >= $1.50, dilution flag = BONUS
locate: available_prob 0.6-0.8; fee 1.0% notional (stress 0.5-3%)
E1 "OPB": short 09:30 open (1% slip)
E2 "PMH rejection": within 3% of PMH then break prior 1-min low; stop PMH*1.02
E3 "post-parabolic": >=3 green 1-min bars ending >30% above open; short first close < prior low
stop: E1 +30-50% (wide tested profitable) or exit on new HOD after 10:30
cover: MOC, or 1/3 at -10%, -20%, close
SSR active -> uptick-only, fill_prob 0.5; halt while short -> reopen fill (model halt chains; allow gap-through-stop)
size: R=0.5%; <=0.5% PM volume; max 3 concurrent
costs: locate fee + $0.004/sh + borrow accrual
```

**S3 — HALT-RESUMPTION continuation (long)**
```
1st/2nd limit-up halt, before 11:00, up>=30%, above VWAP, no halt-down today
on resume: first 1-min bar closes >= halt_price*1.005 w/ vol >= 50% pre-halt bar: buy bar high+$0.01
stop: reopen bar low (skip if >7%)
sell 1/2 at +1.5*stop_dist or into next limit-up final print (CANNOT exit during halt)
NEVER take 3rd+ halt (DWAC pattern); flat by 12:00
```

## (b) HONEST ASSESSMENT

- **S1 (long Warrior)**: prior ~= zero-to-negative after costs. Assets fade 60-75% of day-1 sessions; you're long a negatively-drifting asset and pay the spread exactly when it widens. Cameron proves the discretionary version can work for a top-percentile operator with sub-second execution + audience reflexivity; base rates say the median implementer loses. Presume unprofitable until it survives >=0.5-1% round-trip costs. If any variant survives: most selective (top-1 gapper, catalyst, no-dilution, 9:30-10:30), positive skew, brutal drawdowns, P&L dominated by a handful of squeeze days. Report ex-2020/21 separately.
- **S2 (short fade)**: only variant with published after-cost positive backtests + multi-dataset structural support. Realistic net well below backtest (locate rationing adversely selected, fees, SSR, halt-chain tail: a 3-halt squeeze can be -50-100%+ without a working stop). With wide stops, small size, honest costs — modest positive edge plausibly remains in 2026. **Spend backtest budget here first.**
- **S3 (halt resumption)**: thin sample, execution-dominated, statistically underpowered. Overlay on S1, not standalone.

**Backtest trust requirements:**
1. Survivorship-free universe + point-in-time float + prior closes.
2. Premarket trade data; 1-min or tick bars.
3. LULD halt simulation (no exits during halts, reopen fills, gap-through-stop).
4. SSR state machine.
5. Spread + slippage + participation caps; commissions ~$0.004-0.006/sh.
6. Borrow reality (locate fee, availability negatively correlated with fade quality, buy-ins).
7. Dilution/offering flags; no overnight holds; P&L conditional on dilution flag.
8. Regime splits: 2017-19 / 2020-21 / 2022-24 / 2025-26 separately.
9. No L2/discretion proxies smuggled in — state that the algo tests the mechanical residue.
10. Multiple-testing discipline: hold out most recent 12 months untouched; held-out result is THE result.
