"""Event-loop simulator for one trading day (one or more tickers).

Ordering guarantees (lookahead safety):
  * bars are processed strictly in timestamp order;
  * fills for bar t are processed BEFORE strategy.on_bar(t);
  * orders placed in on_bar(t) are eligible from bar t+1;
  * orders placed in on_premarket_end are eligible from the first RTH bar.

Halts: a gap of >=5 consecutive missing minutes between RTH bars, or an
explicit `halted` flag, is a halt. Nothing fills on halted bars; pending
stops/exits fill at the reopen bar's open (gap-through allowed). SSR: active
if ctx.ssr_active, or triggered when a bar's low touches prev_close*0.90
during RTH; short entries then fill only on upticks with probability 0.5.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as Date, datetime, time, timedelta

import numpy as np
import polars as pl

from fills import Fill, FillConfig, Order, try_fill, _priced
from risk import DayRiskState, RiskConfig, size_from_stop
from schema import DayContext, RTH_OPEN, normalize_bars

HALT_GAP_MIN = 5          # >=5 missing minutes => halt
OPEN_WINDOW_END = time(9, 45)


@dataclass
class Bar:
    ticker: str
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    halted: bool
    premarket: bool
    rth: bool
    in_open_window: bool = False
    post_halt: bool = False
    uptick: bool = False
    reopen: bool = False      # first bar after a halt


@dataclass
class Trade:
    ticker: str
    date: Date
    side: str                 # "long" | "short"
    qty: float
    entry_ts: datetime
    entry_px: float
    exit_ts: datetime
    exit_px: float
    gross: float              # at fill prices, before explicit fees
    gross_ref: float          # at frictionless reference prices
    fees: float               # commissions + locate fees
    net: float                # gross - fees
    entry_tag: str = ""
    exit_tag: str = ""


@dataclass
class _PositionState:
    qty: float = 0.0          # signed; >0 long, <0 short
    entry_px: float = 0.0     # average
    entry_ref: float = 0.0
    entry_ts: datetime | None = None
    entry_fees: float = 0.0   # unamortized entry commissions + locate
    entry_tag: str = ""


@dataclass
class DayResult:
    date: Date
    trades: list[Trade]
    fills: list[Fill]
    log: list[str]
    killed: bool
    ssr_triggered: dict[str, bool]    # tickers that tripped SSR intraday

    @property
    def net(self) -> float:
        return sum(t.net for t in self.trades)


class SimAPI:
    """Strategy-facing surface. Placement helpers return the Order or None."""

    def __init__(self, sim: "DaySimulator"):
        self._sim = sim

    # -- info -------------------------------------------------------------
    def ctx(self, ticker: str) -> DayContext:
        return self._sim.contexts[ticker]

    def position(self, ticker: str) -> float:
        return self._sim.positions[ticker].qty

    def entry_price(self, ticker: str) -> float:
        return self._sim.positions[ticker].entry_px

    def ssr_active(self, ticker: str) -> bool:
        return self._sim.ssr_active[ticker]

    @property
    def killed(self) -> bool:
        return self._sim.risk.killed

    def size(self, entry: float, stop: float) -> int:
        return size_from_stop(self._sim.risk_cfg, entry, stop)

    def log(self, msg: str) -> None:
        self._sim.log.append(msg)

    # -- entries ----------------------------------------------------------
    def enter(self, ticker: str, side: str, qty: float, kind: str = "market",
              price: float | None = None, tag: str = "") -> Order | None:
        return self._sim.place_entry(ticker, side, qty, kind, price, tag)

    # -- exits ------------------------------------------------------------
    def exit_market(self, ticker: str, tag: str = "exit") -> Order | None:
        return self._sim.place_exit(ticker, "market", None, tag)

    def exit_stop(self, ticker: str, trigger: float, tag: str = "stop") -> Order | None:
        return self._sim.place_exit(ticker, "stop", trigger, tag)

    def exit_limit(self, ticker: str, price: float, tag: str = "target") -> Order | None:
        return self._sim.place_exit(ticker, "limit", price, tag)

    def cancel(self, order: Order) -> None:
        order.active = False


class DaySimulator:
    def __init__(self, day_data: dict[str, tuple[pl.DataFrame, DayContext]],
                 strategy, fill_cfg: FillConfig | None = None,
                 risk_cfg: RiskConfig | None = None, seed: int = 0):
        self.strategy = strategy
        self.fill_cfg = fill_cfg or FillConfig()
        self.risk_cfg = risk_cfg or RiskConfig()
        self.risk = DayRiskState(self.risk_cfg)
        self.rng = np.random.default_rng(seed)
        self.contexts: dict[str, DayContext] = {}
        self.positions: dict[str, _PositionState] = {}
        self.orders: dict[str, list[Order]] = {}
        self.ssr_active: dict[str, bool] = {}
        self.ssr_triggered: dict[str, bool] = {}
        self.locate_ok: dict[str, bool | None] = {}   # None = not yet rolled
        self.pm_seen: dict[str, bool] = {}            # premarket_end fired?
        self.seq: dict[str, int] = {}                 # current bar seq / ticker
        self.last_bar: dict[str, Bar | None] = {}
        self.trades: list[Trade] = []
        self.fills: list[Fill] = []
        self.log: list[str] = []
        self.order_log: list[tuple[datetime, str, str, str, float, float | None]] = []
        self._oid = 0
        self._streams: list[list[Bar]] = []
        for tk, (bars, ctx) in day_data.items():
            self.contexts[tk] = ctx
            self.positions[tk] = _PositionState()
            self.orders[tk] = []
            self.ssr_active[tk] = bool(ctx.ssr_active)
            self.ssr_triggered[tk] = False
            self.locate_ok[tk] = None
            self.pm_seen[tk] = False
            self.seq[tk] = -1
            self.last_bar[tk] = None
            self._streams.append(self._to_bars(tk, normalize_bars(bars)))
        self.date = next(iter(self.contexts.values())).date
        self.api = SimAPI(self)

    # ------------------------------------------------------------------ #
    def _to_bars(self, ticker: str, df: pl.DataFrame) -> list[Bar]:
        df = df.filter(pl.col("ticker") == ticker)
        bars: list[Bar] = []
        reopen_until: datetime | None = None
        prev: Bar | None = None
        for r in df.iter_rows(named=True):
            b = Bar(ticker=ticker, ts=r["ts"], open=r["open"], high=r["high"],
                    low=r["low"], close=r["close"], volume=r["volume"],
                    halted=r["halted"], premarket=r["premarket"], rth=r["rth"])
            b.in_open_window = b.rth and b.ts.time() < OPEN_WINDOW_END
            if prev is not None:
                b.uptick = b.close > prev.close
                gap_min = (b.ts - prev.ts).total_seconds() / 60.0 - 1.0
                tape_halt = b.rth and prev.rth and gap_min >= HALT_GAP_MIN
                flag_reopen = prev.halted and not b.halted
                if tape_halt or flag_reopen:
                    b.reopen = True
                    reopen_until = b.ts + timedelta(minutes=self.fill_cfg.post_halt_window_min)
            if reopen_until is not None and b.ts < reopen_until:
                b.post_halt = True
            prev = b
            bars.append(b)
        return bars

    def _next_id(self) -> int:
        self._oid += 1
        return self._oid

    # -- order placement ------------------------------------------------- #
    def place_entry(self, ticker: str, side: str, qty: float, kind: str,
                    price: float | None, tag: str) -> Order | None:
        pos = self.positions[ticker]
        if pos.qty == 0 and not self.risk.can_enter():
            self.log.append(f"{ticker}: entry blocked (killed or max concurrent)")
            return None
        if (pos.qty > 0 and side == "sell") or (pos.qty < 0 and side == "buy"):
            self.log.append(f"{ticker}: entry would flip position; rejected")
            return None
        if side == "sell":                      # short entry: locate required
            if self.locate_ok[ticker] is None:
                self.locate_ok[ticker] = bool(
                    self.rng.random() < self.fill_cfg.locate_available_prob)
            if not self.locate_ok[ticker]:
                self.log.append(f"{ticker}: LOCATE UNAVAILABLE — short entry skipped ({tag})")
                return None
        pm_vol = self.contexts[ticker].pm_volume
        if pm_vol > 0:                          # position <= 1% of premarket vol
            cap = self.fill_cfg.pm_participation * pm_vol
            allowed = cap - abs(pos.qty) - self._pending_entry_qty(ticker)
            if qty > allowed:
                self.log.append(f"{ticker}: entry qty {qty:.0f} capped to "
                                f"{max(allowed, 0):.0f} (1% PM volume)")
                qty = allowed
        qty = float(int(qty))
        if qty < 1:
            return None
        return self._push(ticker, side, qty, kind, price, False, tag)

    def place_exit(self, ticker: str, kind: str, price: float | None,
                   tag: str) -> Order | None:
        pos = self.positions[ticker]
        if pos.qty == 0:
            return None
        side = "sell" if pos.qty > 0 else "buy"
        return self._push(ticker, side, abs(pos.qty), kind, price, True, tag)

    def _push(self, ticker: str, side: str, qty: float, kind: str,
              price: float | None, is_exit: bool, tag: str) -> Order:
        o = Order(id=self._next_id(), ticker=ticker, side=side, qty=qty,
                  kind=kind, price=price, is_exit=is_exit, tag=tag,
                  min_seq=self.seq[ticker] + 1, placed_ts=self._now)
        self.orders[ticker].append(o)
        self.order_log.append((self._now, ticker, side, kind, qty, price))
        return o

    def _pending_entry_qty(self, ticker: str) -> float:
        return sum(o.qty for o in self.orders[ticker] if o.active and not o.is_exit)

    # -- fill application -------------------------------------------------- #
    def _apply_fill(self, order: Order, fill: Fill) -> None:
        pos = self.positions[order.ticker]
        if order.is_exit:
            q = min(fill.qty, abs(pos.qty))
            if q < 1:
                order.active = False
                return
            fill.qty = q
            fill.commission = self.fill_cfg.commission_per_share * q
            sign = 1.0 if pos.qty > 0 else -1.0
            gross = (fill.price - pos.entry_px) * q * sign
            gross_ref = (fill.ref_price - pos.entry_ref) * q * sign
            fee_share = pos.entry_fees * (q / abs(pos.qty))
            fees = fee_share + fill.commission
            self.trades.append(Trade(
                ticker=order.ticker, date=self.date,
                side="long" if sign > 0 else "short", qty=q,
                entry_ts=pos.entry_ts, entry_px=pos.entry_px,
                exit_ts=fill.ts, exit_px=fill.price,
                gross=gross, gross_ref=gross_ref, fees=fees, net=gross - fees,
                entry_tag=pos.entry_tag, exit_tag=order.tag))
            pos.entry_fees -= fee_share
            pos.qty -= sign * q
            order.qty -= q
            if order.qty < 1:
                order.active = False
            if pos.qty == 0:
                self.risk.open_positions -= 1
                for o in self.orders[order.ticker]:   # OCO: kill sibling exits
                    if o.is_exit:
                        o.active = False
                self.positions[order.ticker] = _PositionState()
            self.risk.on_trade_closed(gross - fees)
        else:
            sign = 1.0 if order.side == "buy" else -1.0
            if pos.qty == 0:
                self.risk.open_positions += 1
                pos.entry_ts = fill.ts
                pos.entry_tag = order.tag
            tot = abs(pos.qty) + fill.qty
            pos.entry_px = (pos.entry_px * abs(pos.qty) + fill.price * fill.qty) / tot
            pos.entry_ref = (pos.entry_ref * abs(pos.qty) + fill.ref_price * fill.qty) / tot
            pos.qty += sign * fill.qty
            pos.entry_fees += fill.commission + fill.locate_fee
            order.active = False              # entry remainder cancelled
        self.fills.append(fill)

    # -- main loop --------------------------------------------------------- #
    def run(self) -> DayResult:
        events: list[Bar] = sorted(
            (b for s in self._streams for b in s), key=lambda b: (b.ts, b.ticker))
        self._now = events[0].ts if events else datetime.combine(self.date, RTH_OPEN)
        self.strategy.on_day_start(self.api, self.contexts)
        for bar in events:
            tk = bar.ticker
            self.seq[tk] += 1
            self._now = bar.ts
            if bar.rth and not self.pm_seen[tk]:
                self.pm_seen[tk] = True
                # orders placed here get min_seq == current seq (fill at open)
                self.seq[tk] -= 1
                self.strategy.on_premarket_end(self.api, tk, self.contexts[tk])
                self.seq[tk] += 1
            # SSR trigger check (before fills: conservative for shorts)
            if (bar.rth and not self.ssr_active[tk]
                    and bar.low <= self.contexts[tk].prev_close * 0.90):
                self.ssr_active[tk] = True
                self.ssr_triggered[tk] = True
                self.log.append(f"{tk}: SSR triggered at {bar.ts.time()}")
            for order in list(self.orders[tk]):
                if not order.active:
                    continue
                res = try_fill(self.fill_cfg, order, bar,
                               ssr_active=self.ssr_active[tk],
                               rng=self.rng, seq=self.seq[tk])
                if res.fill is not None:
                    if res.remainder_cancelled > 0:
                        self.log.append(f"{tk}: {res.remainder_cancelled:.0f} sh "
                                        f"remainder cancelled (5% bar participation)")
                    self._apply_fill(order, res.fill)
                elif res.note == "participation_zero" and not order.is_exit:
                    order.active = False
                    self.log.append(f"{tk}: entry cancelled (participation zero)")
            if self.risk.killed:
                self._flatten_after_kill(tk)
            self.strategy.on_bar(self.api, tk, bar)
            self.last_bar[tk] = bar
        self._force_eod_flat()
        self.strategy.on_day_end(self.api)
        return DayResult(date=self.date, trades=self.trades, fills=self.fills,
                         log=self.log, killed=self.risk.killed,
                         ssr_triggered=dict(self.ssr_triggered))

    def _flatten_after_kill(self, ticker: str) -> None:
        for o in self.orders[ticker]:
            if o.active and not o.is_exit:
                o.active = False
        pos = self.positions[ticker]
        if pos.qty != 0 and not any(
                o.active and o.is_exit and o.kind == "market"
                for o in self.orders[ticker]):
            self.place_exit(ticker, "market", None, "kill_switch")

    def _force_eod_flat(self) -> None:
        """Close any residual position at the day's last bar close (treated as
        the closing auction: participation cap waived, normal exit frictions)."""
        for tk, pos in self.positions.items():
            if pos.qty == 0 or self.last_bar[tk] is None:
                continue
            bar = self.last_bar[tk]
            side = "sell" if pos.qty > 0 else "buy"
            price = _priced(self.fill_cfg, side, bar.close,
                            self.fill_cfg.adverse_slip, 1.0)
            q = abs(pos.qty)
            fill = Fill(ts=bar.ts, ticker=tk, side=side, qty=q, price=price,
                        ref_price=bar.close,
                        commission=self.fill_cfg.commission_per_share * q,
                        locate_fee=0.0, is_exit=True, tag="eod_flat")
            o = Order(id=self._next_id(), ticker=tk, side=side, qty=q,
                      kind="market", is_exit=True, tag="eod_flat")
            self._apply_fill(o, fill)
            self.log.append(f"{tk}: forced EOD flat {q:.0f} sh @ {price:.4f}")
