# Kalshi Weather Strategy

NOAA-driven weather strategy bot for Kalshi, adapted from the "weather mispricing" concept:
- Buy when model confidence is high and market YES price is cheap.
- Sell when price mean-reverts above a target.
- Enforce hard risk limits (max open positions, max position size, max daily loss).

## What this repo implements

- NOAA forecast scanner (`api.weather.gov`) for city/day high-temperature estimates
- Kalshi market scanner (`/markets`) for active weather contracts
- Probability model for Kalshi strike types (`greater`, `less`, `between`, etc.)
- Entry/exit rules:
  - Entry: `confidence >= 0.85` and `yes_ask <= 0.15`
  - Exit: `yes_bid >= 0.45`
- Position sizing with capped quarter-Kelly
- Persistent local state (`state/state.json`) with realized PnL and open positions
- `paper` mode (default) and `live` mode (Kalshi authenticated orders)

## Quick start

```bash
cd kalshi-weather-strategy
python -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
```

Run once:

```bash
kalshi-weather run-once
```

Run continuously (default 120s scans):

```bash
kalshi-weather run
```

## Live trading setup

Set these in `.env`:

- `STRATEGY_MODE=live`
- `KALSHI_API_KEY_ID` for your Kalshi API key id
- `KALSHI_PRIVATE_KEY_PATH=<path-to-private-key.pem>`

In live mode, orders are sent to `POST /portfolio/orders` with `fill_or_kill`.

## Notes

- This code signs Kalshi requests using RSA-PSS SHA256 and strips query params from the signed path.
- It signs endpoint paths relative to `KALSHI_BASE_URL` (example: `/portfolio/orders`).
- Use at your own risk. Start in `paper` mode.
- The core idea is to compare NOAA-implied weather outcome probabilities against Kalshi YES prices, then trade only when confidence, price, sizing, and risk gates all agree.
