"""Kalshi fee model.

Verified from kalshi.com fee schedule (July 2026 update):
  taker fee  = ceil_to_cent(0.07   * C * P * (1 - P))
  maker fee  = ceil_to_cent(0.0175 * C * P * (1 - P))
where C = contracts, P = execution price in DOLLARS (0.01..0.99).
Fee is charged per execution (per side). No settlement fee.

This strategy always crosses the spread (fades a spike immediately, exits by
crossing again), so the TAKER fee applies on both entry and exit.

Note: historically Kalshi charged makers 0; the 1.75% maker coefficient is the
2026 schedule. We never rest orders here, so it does not affect results.
"""
from __future__ import annotations

import math

TAKER_COEF = 0.07
MAKER_COEF = 0.0175


def _fee(coef: float, contracts: int, price_cents: int) -> float:
    """Fee in dollars for one execution of `contracts` at `price_cents`."""
    if contracts <= 0:
        return 0.0
    p = price_cents / 100.0
    raw = coef * contracts * p * (1.0 - p)
    # Round UP to the next cent (Kalshi's stated rule).
    return math.ceil(raw * 100.0 - 1e-9) / 100.0


def taker_fee(contracts: int, price_cents: int) -> float:
    return _fee(TAKER_COEF, contracts, price_cents)


def maker_fee(contracts: int, price_cents: int) -> float:
    return _fee(MAKER_COEF, contracts, price_cents)


if __name__ == "__main__":
    # sanity: 100 contracts at 50c -> 0.07*100*0.25 = $1.75
    assert taker_fee(100, 50) == 1.75, taker_fee(100, 50)
    # 1 contract at 50c -> 0.0175 -> ceil to $0.02
    assert taker_fee(1, 50) == 0.02, taker_fee(1, 50)
    # 10 contracts at 10c -> 0.07*10*0.09 = 0.063 -> $0.07
    assert taker_fee(10, 10) == 0.07, taker_fee(10, 10)
    print("fee sanity OK")
