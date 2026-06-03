from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(slots=True)
class MarketQuote:
    ticker: str
    series_ticker: str
    title: str
    city: str
    target_date: date
    strike_type: str
    floor_strike: float | None
    cap_strike: float | None
    yes_bid: float
    yes_ask: float


@dataclass(slots=True)
class ForecastDistribution:
    mean_f: float
    sigma_f: float
    horizon_hours: float


@dataclass(slots=True)
class Signal:
    action: str
    ticker: str
    count: int
    limit_price: float
    confidence: float
    reason: str


@dataclass(slots=True)
class Position:
    ticker: str
    count: int
    avg_entry: float
    opened_at: str
