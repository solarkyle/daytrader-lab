"""Strategy ABC. Strategies see history only; orders placed during a callback
become eligible from the NEXT bar (on_premarket_end orders may fill on the
opening bar). All interaction goes through the SimAPI handed to callbacks."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from schema import DayContext
    from sim import Bar, SimAPI


class Strategy(ABC):
    """One instance per day (runner constructs a fresh one for each day)."""

    def on_day_start(self, api: "SimAPI", contexts: dict[str, "DayContext"]) -> None:
        """Called once before the first bar of the day."""

    def on_premarket_end(self, api: "SimAPI", ticker: str, ctx: "DayContext") -> None:
        """Called per ticker just before its first RTH bar is processed.
        Orders placed here are eligible to fill on the 09:30 bar."""

    @abstractmethod
    def on_bar(self, api: "SimAPI", ticker: str, bar: "Bar") -> None:
        """Called for every bar (premarket and RTH), after fills for that bar."""

    def on_day_end(self, api: "SimAPI") -> None:
        """Called after the last bar (positions already force-flattened)."""
