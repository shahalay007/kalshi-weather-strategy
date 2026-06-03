from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List

from dotenv import load_dotenv


DEFAULT_SERIES_TICKERS = [
    "KXHIGHDEN",
    "KXHIGHCHI",
    "KXHIGHMIA",
    "KXHIGHNY",
    "KXHIGHTSEA",
    "KXHIGHAUS",
    "KXHIGHHOU",
    "KXHIGHLAX",
    "KXHIGHPHIL",
]


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return int(value)


def _get_float(name: str, default: float) -> float:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return float(value)


def _get_csv(name: str, default: List[str]) -> List[str]:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return [part.strip() for part in value.split(",") if part.strip()]


@dataclass(slots=True)
class Config:
    mode: str
    base_url: str
    api_key_id: str
    private_key_path: Path | None
    scan_interval_seconds: int
    bankroll: float
    kelly_fraction: float
    min_confidence: float
    max_entry_price: float
    exit_price: float
    max_position_dollars: float
    max_open_positions: int
    max_daily_loss_dollars: float
    min_trade_dollars: float
    series_tickers: List[str]
    noaa_user_agent: str
    state_file: Path

    @property
    def is_live(self) -> bool:
        return self.mode.lower() == "live"



def load_config() -> Config:
    load_dotenv()

    private_key_path_value = os.getenv("KALSHI_PRIVATE_KEY_PATH", "").strip()
    private_key_path = Path(private_key_path_value) if private_key_path_value else None

    state_dir = Path("state")
    state_dir.mkdir(parents=True, exist_ok=True)

    config = Config(
        mode=os.getenv("STRATEGY_MODE", "paper").strip().lower(),
        base_url=os.getenv("KALSHI_BASE_URL", "https://api.elections.kalshi.com/trade-api/v2").rstrip("/"),
        api_key_id=os.getenv("KALSHI_API_KEY_ID", "").strip(),
        private_key_path=private_key_path,
        scan_interval_seconds=_get_int("STRATEGY_SCAN_INTERVAL_SECONDS", 120),
        bankroll=_get_float("STRATEGY_BANKROLL", 100.0),
        kelly_fraction=_get_float("STRATEGY_KELLY_FRACTION", 0.25),
        min_confidence=_get_float("STRATEGY_MIN_CONFIDENCE", 0.85),
        max_entry_price=_get_float("STRATEGY_MAX_ENTRY_PRICE", 0.15),
        exit_price=_get_float("STRATEGY_EXIT_PRICE", 0.45),
        max_position_dollars=_get_float("STRATEGY_MAX_POSITION_DOLLARS", 2.0),
        max_open_positions=_get_int("STRATEGY_MAX_OPEN_POSITIONS", 5),
        max_daily_loss_dollars=_get_float("STRATEGY_MAX_DAILY_LOSS_DOLLARS", 50.0),
        min_trade_dollars=_get_float("STRATEGY_MIN_TRADE_DOLLARS", 1.0),
        series_tickers=_get_csv("STRATEGY_SERIES_TICKERS", DEFAULT_SERIES_TICKERS),
        noaa_user_agent=os.getenv("NOAA_USER_AGENT", "kalshi-weather-strategy/0.1 (local@localhost)").strip(),
        state_file=state_dir / "state.json",
    )

    if config.mode not in {"paper", "live"}:
        raise ValueError("STRATEGY_MODE must be 'paper' or 'live'")

    if config.is_live:
        if not config.api_key_id:
            raise ValueError("KALSHI_API_KEY_ID is required in live mode")
        if config.private_key_path is None:
            raise ValueError("KALSHI_PRIVATE_KEY_PATH is required in live mode")

    return config
