"""Pessimistic fill simulator.

Every fill is computed off a *reference price* (bar open, or the stop/limit
trigger) and then made worse: half-spread + adverse slippage (buys pay up,
sells receive less). Stops through a gap fill at the gap price, not the stop.
Participation caps limit fill size; commissions and locate fees are explicit.

Fill.ref_price preserves the frictionless reference so tests can verify that
random-walk gross-at-ref P&L is ~zero while net is ~= -costs (Gate H).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class FillConfig:
    # (price_band_upper, spread_bps): base full spread for price < band_upper.
    spread_bands: tuple[tuple[float, float], ...] = (
        (2.0, 100.0), (5.0, 60.0), (10.0, 40.0), (20.0, 30.0), (float("inf"), 20.0),
    )
    open_spread_mult: float = 2.0        # first 15 min of RTH
    post_halt_spread_mult: float = 2.0   # first 10 min after a halt reopen
    post_halt_window_min: int = 10
    adverse_slip: float = 0.005          # 0.5% on ordinary entries/exits
    stop_slip: float = 0.02             # 2% on stop-outs
    bar_participation: float = 0.05      # fill <= 5% of current bar volume
    pm_participation: float = 0.01       # position <= 1% of premarket volume
    commission_per_share: float = 0.005
    locate_fee_pct: float = 0.01         # of entry notional, shorts only
    locate_available_prob: float = 0.7   # per ticker-day; miss => shorts skipped

    def half_spread_frac(self, price: float, mult: float = 1.0) -> float:
        for upper, bps in self.spread_bands:
            if price < upper:
                return bps / 10_000.0 / 2.0 * mult
        return self.spread_bands[-1][1] / 10_000.0 / 2.0 * mult


@dataclass
class Order:
    id: int
    ticker: str
    side: str                 # "buy" | "sell"
    qty: float
    kind: str                 # "market" | "stop" | "limit"
    price: float | None = None  # stop trigger or limit price
    is_exit: bool = False     # exits use stop_slip on stops, persist partials
    tag: str = ""
    min_seq: int = 0          # first bar sequence at which order may fill
    active: bool = True
    placed_ts: datetime | None = None


@dataclass
class Fill:
    ts: datetime
    ticker: str
    side: str
    qty: float
    price: float              # actual fill price (frictions included)
    ref_price: float          # frictionless reference (pre spread/slip)
    commission: float
    locate_fee: float
    is_exit: bool
    tag: str


@dataclass
class BarView:
    """Minimal bar info the fill engine needs."""
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    halted: bool
    in_open_window: bool      # first 15 min of RTH
    post_halt: bool           # within post-halt spread window
    uptick: bool              # close > previous bar close


@dataclass
class FillResult:
    fill: Fill | None
    remainder_cancelled: float = 0.0
    note: str = ""


def _priced(cfg: FillConfig, side: str, ref: float, slip: float, mult: float) -> float:
    """Apply half-spread + slippage adversely."""
    hs = cfg.half_spread_frac(ref, mult)
    return ref * (1 + hs + slip) if side == "buy" else ref * (1 - hs - slip)


def try_fill(cfg: FillConfig, order: Order, bar: BarView, *,
             ssr_active: bool, rng, seq: int) -> FillResult:
    """Attempt to fill `order` against `bar`. Returns FillResult(fill=None)
    if the order does not (yet) fill. Mutates nothing."""
    if not order.active or seq < order.min_seq or bar.halted:
        return FillResult(None, note="halted" if bar.halted else "")

    mult = 1.0
    if bar.in_open_window:
        mult = max(mult, cfg.open_spread_mult)
    if bar.post_halt:
        mult = max(mult, cfg.post_halt_spread_mult)

    ref: float | None = None
    slip = cfg.adverse_slip
    limit_cap = False
    if order.kind == "market":
        ref = bar.open
    elif order.kind == "stop":
        assert order.price is not None
        if order.side == "buy" and bar.high >= order.price:
            ref = max(order.price, bar.open)      # gap-through: fill at open
        elif order.side == "sell" and bar.low <= order.price:
            ref = min(order.price, bar.open)
        if order.is_exit:
            slip = cfg.stop_slip
    elif order.kind == "limit":
        assert order.price is not None
        if order.side == "buy" and bar.low < order.price:
            ref = order.price
        elif order.side == "sell" and bar.high > order.price:
            ref = order.price
        limit_cap = True
    if ref is None:
        return FillResult(None)

    # SSR: short-sale ENTRIES only fill on upticks, and then only half the time.
    if ssr_active and order.side == "sell" and not order.is_exit:
        if not bar.uptick:
            return FillResult(None, note="ssr_no_uptick")
        if rng.random() >= 0.5:
            return FillResult(None, note="ssr_missed_uptick")

    # Participation: never more than 5% of this bar's volume.
    max_qty = cfg.bar_participation * bar.volume
    qty = min(order.qty, max_qty)
    if qty < 1:
        return FillResult(None, note="participation_zero")
    qty = float(int(qty))
    cancelled = 0.0
    if qty < order.qty and not order.is_exit:
        cancelled = order.qty - qty               # entry remainder cancelled

    price = ref if limit_cap else _priced(cfg, order.side, ref, slip, mult)
    commission = cfg.commission_per_share * qty
    locate_fee = 0.0
    if order.side == "sell" and not order.is_exit:  # short entry
        locate_fee = cfg.locate_fee_pct * price * qty
    fill = Fill(ts=bar.ts, ticker=order.ticker, side=order.side, qty=qty,
                price=price, ref_price=ref, commission=commission,
                locate_fee=locate_fee, is_exit=order.is_exit, tag=order.tag)
    return FillResult(fill, remainder_cancelled=cancelled)
