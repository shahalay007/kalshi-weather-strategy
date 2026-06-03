from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Dict

from .models import Position


@dataclass(slots=True)
class BotState:
    state_date: str
    daily_realized_pnl: float = 0.0
    positions: Dict[str, Position] = field(default_factory=dict)

    @classmethod
    def empty(cls) -> "BotState":
        return cls(state_date=date.today().isoformat())

    def rollover_if_needed(self, today: date) -> None:
        if self.state_date != today.isoformat():
            self.state_date = today.isoformat()
            self.daily_realized_pnl = 0.0

    def open_positions_count(self) -> int:
        return sum(1 for pos in self.positions.values() if pos.count > 0)

    def get_position(self, ticker: str) -> Position | None:
        return self.positions.get(ticker)

    def upsert_position(self, ticker: str, count: int, avg_entry: float, opened_at: str | None = None) -> None:
        if count <= 0:
            self.positions.pop(ticker, None)
            return
        self.positions[ticker] = Position(
            ticker=ticker,
            count=int(count),
            avg_entry=float(avg_entry),
            opened_at=opened_at or datetime.utcnow().isoformat(),
        )

    def apply_buy_fill(self, ticker: str, count: int, fill_price: float, ts: str | None = None) -> None:
        if count <= 0:
            return

        current = self.positions.get(ticker)
        if current is None:
            self.positions[ticker] = Position(
                ticker=ticker,
                count=count,
                avg_entry=fill_price,
                opened_at=ts or datetime.utcnow().isoformat(),
            )
            return

        new_count = current.count + count
        weighted_avg = ((current.avg_entry * current.count) + (fill_price * count)) / new_count
        current.count = int(new_count)
        current.avg_entry = float(weighted_avg)

    def apply_sell_fill(self, ticker: str, count: int, fill_price: float) -> float:
        if count <= 0:
            return 0.0

        current = self.positions.get(ticker)
        if current is None:
            return 0.0

        exit_count = min(count, current.count)
        pnl = (fill_price - current.avg_entry) * exit_count
        self.daily_realized_pnl += pnl

        remaining = current.count - exit_count
        if remaining <= 0:
            self.positions.pop(ticker, None)
        else:
            current.count = int(remaining)

        return pnl


class StateStore:
    def __init__(self, path: Path):
        self.path = path

    def load(self) -> BotState:
        if not self.path.exists():
            return BotState.empty()

        raw = json.loads(self.path.read_text())
        positions_raw = raw.get("positions", {})
        positions: Dict[str, Position] = {}
        for ticker, payload in positions_raw.items():
            positions[ticker] = Position(
                ticker=ticker,
                count=int(payload.get("count", 0)),
                avg_entry=float(payload.get("avg_entry", 0.0)),
                opened_at=str(payload.get("opened_at", "")),
            )

        state = BotState(
            state_date=str(raw.get("state_date", date.today().isoformat())),
            daily_realized_pnl=float(raw.get("daily_realized_pnl", 0.0)),
            positions=positions,
        )
        return state

    def save(self, state: BotState) -> None:
        payload = {
            "state_date": state.state_date,
            "daily_realized_pnl": state.daily_realized_pnl,
            "positions": {ticker: asdict(pos) for ticker, pos in state.positions.items()},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, indent=2, sort_keys=True))
