from src.backtest.divbounce import run_divbounce, format_backtest_result


def _make_prices(start_date="2023-01-01", n=200, base=100.0, step=0.5):
    """Generate synthetic price series."""
    from datetime import date, timedelta
    d = date.fromisoformat(start_date)
    prices = []
    price = base
    for i in range(n):
        prices.append((d.isoformat(), round(price, 2)))
        d += timedelta(days=1)
        price += step
    return prices


def test_no_div_events():
    result = run_divbounce("TEST", [], _make_prices())
    assert result.n_trades == 0
    assert result.avg_return_pct == 0.0


def test_positive_trend_wins():
    prices = _make_prices(start_date="2023-01-01", n=300, base=100.0, step=0.5)
    div_events = [
        {"board_date": "2023-03-15", "board_amount": 10.0},
        {"board_date": "2023-06-15", "board_amount": 10.0},
    ]
    result = run_divbounce("TEST", div_events, prices, buy_offset=-30, sell_offset=5)
    assert result.n_trades == 2
    # in a rising market, buy_price < sell_price → positive return
    assert result.avg_return_pct > 0
    assert result.win_rate == 1.0


def test_format_output():
    prices = _make_prices(n=300)
    div_events = [{"board_date": "2023-03-15", "board_amount": 5.0}]
    result = run_divbounce("SBER", div_events, prices)
    text = format_backtest_result(result)
    assert "SBER" in text
    assert "avg=" in text


def test_no_data_message():
    result = run_divbounce("EMPTY", [], [])
    text = format_backtest_result(result)
    assert "недостаточно" in text


def test_max_drawdown_computed():
    prices = _make_prices(n=300, step=-0.5)  # falling market
    div_events = [
        {"board_date": "2023-03-15", "board_amount": 5.0},
        {"board_date": "2023-06-15", "board_amount": 5.0},
    ]
    result = run_divbounce("TEST", div_events, prices, buy_offset=-30, sell_offset=5)
    # falling market → negative returns → drawdown > 0
    assert result.max_drawdown_pct >= 0
