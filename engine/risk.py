"""R-based position sizing, kill switch, and day-level risk state."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RiskConfig:
    risk_per_trade: float = 100.0     # $ risked per trade ("1R")
    max_concurrent: int = 3           # across tickers within the day
    daily_kill_r: float = -2.0        # realized day net <= -2R => day over
    max_shares: float = 1e9           # absolute sanity cap


def size_from_stop(cfg: RiskConfig, entry: float, stop: float) -> int:
    """Shares = risk$ / stop distance. Returns 0 if stop distance degenerate."""
    dist = abs(entry - stop)
    if dist <= 0 or entry <= 0:
        return 0
    return int(min(cfg.risk_per_trade / dist, cfg.max_shares))


@dataclass
class DayRiskState:
    cfg: RiskConfig
    realized_net: float = 0.0
    open_positions: int = 0
    killed: bool = False
    log: list[str] = field(default_factory=list)

    def on_trade_closed(self, net_pnl: float) -> None:
        self.realized_net += net_pnl
        if not self.killed and self.realized_net <= self.cfg.daily_kill_r * self.cfg.risk_per_trade:
            self.killed = True
            self.log.append(
                f"KILL SWITCH: realized net {self.realized_net:.2f} <= "
                f"{self.cfg.daily_kill_r:.1f}R; no new entries, flattening")

    def can_enter(self) -> bool:
        return (not self.killed) and self.open_positions < self.cfg.max_concurrent
