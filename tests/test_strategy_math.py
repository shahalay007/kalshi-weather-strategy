from kalshi_weather_strategy.strategy import kelly_fraction, position_size, yes_probability


def test_yes_probability_greater():
    p = yes_probability(
        strike_type="greater",
        floor_strike=74,
        cap_strike=None,
        mean_f=76,
        sigma_f=2.0,
    )
    assert 0.5 < p < 1.0


def test_yes_probability_between():
    p = yes_probability(
        strike_type="between",
        floor_strike=74,
        cap_strike=76,
        mean_f=75,
        sigma_f=1.5,
    )
    assert 0.2 < p < 0.9


def test_kelly_positive_for_edge():
    k = kelly_fraction(probability=0.90, entry_price=0.15)
    assert k > 0.0


def test_position_size_caps_notional():
    size = position_size(
        probability=0.9,
        entry_price=0.10,
        bankroll=100,
        kelly_fraction_scale=0.25,
        max_position_dollars=2.0,
        min_trade_dollars=1.0,
    )
    assert size.contracts == 20
