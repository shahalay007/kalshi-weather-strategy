from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, List, Tuple

from .config import Config
from .kalshi_client import KalshiClient, KalshiError
from .models import ForecastDistribution, MarketQuote, Signal
from .noaa import CITY_ALIASES, NOAAClient, NOAAError
from .state import BotState, StateStore
from .strategy import position_size, yes_probability


TICKER_DATE_RE = re.compile(r"-(\d{2}[A-Z]{3}\d{2})-")
MONTHS = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}


@dataclass(slots=True)
class DecisionContext:
    market: MarketQuote
    forecast: ForecastDistribution
    confidence: float


class WeatherStrategyBot:
    def __init__(self, config: Config):
        self.config = config
        self.state_store = StateStore(config.state_file)
        self.kalshi = KalshiClient(
            base_url=config.base_url,
            api_key_id=config.api_key_id,
            private_key_path=config.private_key_path,
        )
        self.noaa = NOAAClient(user_agent=config.noaa_user_agent)

    @staticmethod
    def _parse_target_date_from_ticker(ticker: str) -> date | None:
        match = TICKER_DATE_RE.search(ticker)
        if not match:
            return None
        token = match.group(1)
        year = 2000 + int(token[0:2])
        month = MONTHS.get(token[2:5])
        day = int(token[5:7])
        if month is None:
            return None
        return date(year=year, month=month, day=day)

    @staticmethod
    def _infer_city_from_text(title: str) -> str | None:
        text = title.lower().replace("**", " ")
        for alias, canonical in CITY_ALIASES.items():
            if alias in text:
                return canonical
        return None

    @staticmethod
    def _best_yes_ask(market: Dict) -> float | None:
        direct = market.get("yes_ask_dollars")
        no_bid = market.get("no_bid_dollars")

        candidates: List[float] = []
        if direct is not None:
            candidates.append(float(direct))
        if no_bid is not None:
            candidates.append(1.0 - float(no_bid))

        candidates = [value for value in candidates if 0.0 < value < 1.0]
        if not candidates:
            return None
        return min(candidates)

    @staticmethod
    def _best_yes_bid(market: Dict) -> float | None:
        direct = market.get("yes_bid_dollars")
        no_ask = market.get("no_ask_dollars")

        candidates: List[float] = []
        if direct is not None:
            candidates.append(float(direct))
        if no_ask is not None:
            candidates.append(1.0 - float(no_ask))

        candidates = [value for value in candidates if 0.0 < value < 1.0]
        if not candidates:
            return None
        return max(candidates)

    def _collect_markets(self) -> List[MarketQuote]:
        quotes: List[MarketQuote] = []

        for series_ticker in self.config.series_tickers:
            try:
                raw_markets = self.kalshi.get_markets_for_series(series_ticker=series_ticker, status="open")
            except KalshiError as exc:
                print(f"[WARN] Skipping series {series_ticker}: {exc}")
                continue

            for market in raw_markets:
                if market.get("status") != "active":
                    continue

                strike_type = str(market.get("strike_type") or "").strip().lower()
                if strike_type not in {"greater", "greater_or_equal", "less", "less_or_equal", "between"}:
                    continue

                title = str(market.get("title") or "")
                city = self._infer_city_from_text(title)
                if not city:
                    continue

                yes_ask = self._best_yes_ask(market)
                yes_bid = self._best_yes_bid(market)
                if yes_ask is None or yes_bid is None:
                    continue

                ticker = str(market.get("ticker") or "")
                if not ticker:
                    continue

                target_date = self._parse_target_date_from_ticker(ticker)
                if target_date is None:
                    close_time_raw = market.get("close_time")
                    if close_time_raw:
                        target_date = datetime.fromisoformat(close_time_raw.replace("Z", "+00:00")).date()
                    else:
                        continue

                quotes.append(
                    MarketQuote(
                        ticker=ticker,
                        series_ticker=series_ticker,
                        title=title,
                        city=city,
                        target_date=target_date,
                        strike_type=strike_type,
                        floor_strike=float(market["floor_strike"]) if market.get("floor_strike") is not None else None,
                        cap_strike=float(market["cap_strike"]) if market.get("cap_strike") is not None else None,
                        yes_bid=float(yes_bid),
                        yes_ask=float(yes_ask),
                    )
                )

        return quotes

    def _sync_live_positions(self, state: BotState, tracked_tickers: set[str]) -> None:
        if not self.config.is_live:
            return

        positions = self.kalshi.get_positions()
        external: Dict[str, Tuple[int, float]] = {}

        for item in positions:
            ticker = str(item.get("ticker") or "")
            if ticker not in tracked_tickers:
                continue

            position_count = int(float(item.get("position_fp", "0")))
            if position_count <= 0:
                continue

            exposure = float(item.get("market_exposure_dollars", "0"))
            avg_entry = exposure / position_count if position_count else 0.0
            external[ticker] = (position_count, avg_entry)

        for ticker in list(state.positions.keys()):
            if ticker in tracked_tickers and ticker not in external:
                state.positions.pop(ticker, None)

        for ticker, (count, avg_entry) in external.items():
            state.upsert_position(ticker=ticker, count=count, avg_entry=avg_entry)

    def _build_decisions(self, state: BotState, quotes: List[MarketQuote]) -> List[DecisionContext]:
        forecast_cache: Dict[Tuple[str, date], ForecastDistribution] = {}
        decisions: List[DecisionContext] = []

        for quote in quotes:
            cache_key = (quote.city, quote.target_date)
            distribution = forecast_cache.get(cache_key)
            if distribution is None:
                try:
                    distribution = self.noaa.estimate_daily_high_distribution(quote.city, quote.target_date)
                except NOAAError as exc:
                    print(f"[WARN] NOAA failed for {quote.city} {quote.target_date}: {exc}")
                    continue
                forecast_cache[cache_key] = distribution

            confidence = yes_probability(
                strike_type=quote.strike_type,
                floor_strike=quote.floor_strike,
                cap_strike=quote.cap_strike,
                mean_f=distribution.mean_f,
                sigma_f=distribution.sigma_f,
            )

            decisions.append(DecisionContext(market=quote, forecast=distribution, confidence=confidence))

        return decisions

    def _entry_signal(self, state: BotState, context: DecisionContext) -> Signal | None:
        quote = context.market
        confidence = context.confidence

        if state.get_position(quote.ticker) is not None:
            return None

        if confidence < self.config.min_confidence:
            return None

        if quote.yes_ask > self.config.max_entry_price:
            return None

        if state.open_positions_count() >= self.config.max_open_positions:
            return None

        if state.daily_realized_pnl <= -self.config.max_daily_loss_dollars:
            return None

        sizing = position_size(
            probability=confidence,
            entry_price=quote.yes_ask,
            bankroll=self.config.bankroll,
            kelly_fraction_scale=self.config.kelly_fraction,
            max_position_dollars=self.config.max_position_dollars,
            min_trade_dollars=self.config.min_trade_dollars,
        )

        if sizing.contracts < 1:
            return None

        return Signal(
            action="buy",
            ticker=quote.ticker,
            count=sizing.contracts,
            limit_price=quote.yes_ask,
            confidence=confidence,
            reason=f"entry: conf={confidence:.3f}, ask={quote.yes_ask:.3f}",
        )

    def _exit_signal(self, state: BotState, context: DecisionContext) -> Signal | None:
        quote = context.market
        position = state.get_position(quote.ticker)
        if position is None:
            return None

        if quote.yes_bid < self.config.exit_price:
            return None

        return Signal(
            action="sell",
            ticker=quote.ticker,
            count=position.count,
            limit_price=quote.yes_bid,
            confidence=context.confidence,
            reason=f"exit: bid={quote.yes_bid:.3f} >= {self.config.exit_price:.3f}",
        )

    def _place_live_order(self, signal: Signal) -> tuple[int, float]:
        payload = {
            "ticker": signal.ticker,
            "side": "yes",
            "action": signal.action,
            "count": signal.count,
            "yes_price_dollars": self.kalshi.format_price_dollars(signal.limit_price),
            "time_in_force": "fill_or_kill",
            "client_order_id": str(uuid.uuid4()),
        }
        if signal.action == "sell":
            payload["reduce_only"] = True

        response = self.kalshi.create_order(payload)
        order = response.get("order", {})

        fill_count = self.kalshi.parse_count_fp(order.get("fill_count_fp"))
        fill_price = float(order.get("yes_price_dollars", signal.limit_price))
        return fill_count, fill_price

    def _execute_signal(self, state: BotState, signal: Signal) -> None:
        if self.config.is_live:
            fill_count, fill_price = self._place_live_order(signal)
            if fill_count <= 0:
                print(f"[LIVE] {signal.ticker} {signal.action.upper()} not filled")
                return
        else:
            fill_count = signal.count
            fill_price = signal.limit_price

        if signal.action == "buy":
            state.apply_buy_fill(signal.ticker, fill_count, fill_price)
            print(
                f"[{self.config.mode.upper()}] BUY {signal.ticker} x{fill_count} @ {fill_price:.3f} | {signal.reason}"
            )
        else:
            pnl = state.apply_sell_fill(signal.ticker, fill_count, fill_price)
            print(
                f"[{self.config.mode.upper()}] SELL {signal.ticker} x{fill_count} @ {fill_price:.3f} | pnl={pnl:+.2f} | {signal.reason}"
            )

    def run_once(self) -> None:
        today = date.today()
        state = self.state_store.load()
        state.rollover_if_needed(today)

        quotes = self._collect_markets()
        tracked_tickers = {quote.ticker for quote in quotes}

        if self.config.is_live:
            self._sync_live_positions(state, tracked_tickers)

        decisions = self._build_decisions(state, quotes)

        signals: List[Signal] = []
        for context in decisions:
            exit_signal = self._exit_signal(state, context)
            if exit_signal is not None:
                signals.append(exit_signal)
                continue

            entry_signal = self._entry_signal(state, context)
            if entry_signal is not None:
                signals.append(entry_signal)

        # Execute exits first, then entries by confidence descending.
        exits = [s for s in signals if s.action == "sell"]
        entries = sorted((s for s in signals if s.action == "buy"), key=lambda item: item.confidence, reverse=True)

        for signal in exits + entries:
            if signal.action == "buy" and state.daily_realized_pnl <= -self.config.max_daily_loss_dollars:
                print("[RISK] Daily loss limit reached. Skipping remaining buys.")
                break
            self._execute_signal(state, signal)

        self.state_store.save(state)

        print(
            f"Done: markets={len(quotes)} open_positions={state.open_positions_count()} "
            f"daily_realized={state.daily_realized_pnl:+.2f}"
        )



def run_strategy_once(config: Config) -> None:
    bot = WeatherStrategyBot(config)
    try:
        bot.run_once()
    except (KalshiError, Exception) as exc:
        print(f"Strategy run failed: {exc}")
        raise
