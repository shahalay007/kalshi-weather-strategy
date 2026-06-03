from __future__ import annotations

import math
from dataclasses import dataclass


def normal_cdf(x: float, mean: float, sigma: float) -> float:
    if sigma <= 0:
        return 1.0 if x >= mean else 0.0
    z = (x - mean) / (sigma * math.sqrt(2.0))
    return 0.5 * (1.0 + math.erf(z))


def yes_probability(
    strike_type: str,
    floor_strike: float | None,
    cap_strike: float | None,
    mean_f: float,
    sigma_f: float,
) -> float:
    st = strike_type.lower()

    if st == "greater":
        if floor_strike is None:
            return 0.0
        return 1.0 - normal_cdf(floor_strike + 0.5, mean_f, sigma_f)

    if st == "greater_or_equal":
        if floor_strike is None:
            return 0.0
        return 1.0 - normal_cdf(floor_strike - 0.5, mean_f, sigma_f)

    if st == "less":
        if cap_strike is None and floor_strike is None:
            return 0.0
        strike = cap_strike if cap_strike is not None else floor_strike
        return normal_cdf(strike - 0.5, mean_f, sigma_f)

    if st == "less_or_equal":
        if cap_strike is None and floor_strike is None:
            return 0.0
        strike = cap_strike if cap_strike is not None else floor_strike
        return normal_cdf(strike + 0.5, mean_f, sigma_f)

    if st == "between":
        if floor_strike is None or cap_strike is None:
            return 0.0
        low = normal_cdf(floor_strike - 0.5, mean_f, sigma_f)
        high = normal_cdf(cap_strike + 0.5, mean_f, sigma_f)
        return max(0.0, min(1.0, high - low))

    return 0.0


def kelly_fraction(probability: float, entry_price: float) -> float:
    if entry_price <= 0.0 or entry_price >= 1.0:
        return 0.0
    p = max(0.0, min(1.0, probability))
    q = 1.0 - p
    b = (1.0 - entry_price) / entry_price
    value = (p * b - q) / b
    return max(0.0, value)


@dataclass(slots=True)
class SizeResult:
    contracts: int
    target_dollars: float
    kelly: float


def position_size(
    probability: float,
    entry_price: float,
    bankroll: float,
    kelly_fraction_scale: float,
    max_position_dollars: float,
    min_trade_dollars: float,
) -> SizeResult:
    kelly = kelly_fraction(probability, entry_price)
    target = bankroll * kelly * kelly_fraction_scale
    target = min(target, max_position_dollars)

    if target < min_trade_dollars or entry_price <= 0:
        return SizeResult(contracts=0, target_dollars=target, kelly=kelly)

    contracts = int(target / entry_price)
    return SizeResult(contracts=max(0, contracts), target_dollars=target, kelly=kelly)
