from src.screener import format_screener_table


def test_format_empty():
    result = format_screener_table([])
    assert "Нет" in result


def test_format_rows():
    rows = [
        {"ticker": "SBER", "period": "2024-FY", "revenue": 3_000_000,
         "ebitda": 600_000, "net_profit": 200_000, "ebitda_yoy_pct": 25.0, "revenue_yoy_pct": 10.0},
    ]
    result = format_screener_table(rows)
    assert "SBER" in result
    assert "+25.0%" in result
    assert "3,000,000" in result


def test_format_none_values():
    rows = [{"ticker": "X", "period": "Q1", "revenue": None, "ebitda": None,
             "net_profit": None, "ebitda_yoy_pct": 22.0, "revenue_yoy_pct": None}]
    result = format_screener_table(rows)
    assert "—" in result
    assert "+22.0%" in result
