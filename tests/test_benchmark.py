from scripts.benchmark import compute_sector_metrics, format_benchmark_table


SECTORS = {"SBER": "banks", "LKOH": "energy", "GAZP": "energy"}

REPORTS = [
    {"ticker": "SBER", "period": "2024-FY", "revenue": 2_000_000, "ebitda": 400_000,
     "net_profit": 100_000, "ebitda_yoy_pct": 20.0, "revenue_yoy_pct": 10.0},
    {"ticker": "LKOH", "period": "2024-FY", "revenue": 5_000_000, "ebitda": 1_500_000,
     "net_profit": 500_000, "ebitda_yoy_pct": 15.0, "revenue_yoy_pct": 8.0},
    {"ticker": "GAZP", "period": "2024-FY", "revenue": 8_000_000, "ebitda": 2_400_000,
     "net_profit": 800_000, "ebitda_yoy_pct": -5.0, "revenue_yoy_pct": -3.0},
]


def test_sector_grouping():
    metrics = compute_sector_metrics(REPORTS, SECTORS)
    assert "banks" in metrics
    assert "energy" in metrics
    assert metrics["banks"]["n"] == 1
    assert metrics["energy"]["n"] == 2


def test_ebitda_margin_calculation():
    metrics = compute_sector_metrics(REPORTS, SECTORS)
    # SBER: 400_000 / 2_000_000 = 20%
    assert abs(metrics["banks"]["avg_ebitda_margin"] - 20.0) < 0.1


def test_energy_avg_growth():
    metrics = compute_sector_metrics(REPORTS, SECTORS)
    # energy: (8.0 + -3.0) / 2 = 2.5
    assert abs(metrics["energy"]["avg_revenue_growth"] - 2.5) < 0.1


def test_format_table_output():
    metrics = compute_sector_metrics(REPORTS, SECTORS)
    table = format_benchmark_table(metrics)
    assert "banks" in table
    assert "energy" in table
    assert "|" in table


def test_empty_reports():
    result = format_benchmark_table({})
    assert "Нет данных" in result
