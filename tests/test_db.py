import os
import pytest
import aiosqlite

os.environ["MOEX_DB_PATH"] = ":memory:"

from src.db.client import (
    init_db,
    upsert_report,
    upsert_div_event,
    get_screener_rows,
    get_div_events_pending_alert,
    mark_alerted,
    get_all_reports,
)


@pytest.fixture
async def db():
    async with aiosqlite.connect(":memory:") as conn:
        # init schema inline
        await conn.executescript("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL, period TEXT NOT NULL,
                revenue REAL, ebitda REAL, net_profit REAL,
                ebitda_yoy_pct REAL, revenue_yoy_pct REAL,
                source_url TEXT, ts TEXT NOT NULL,
                UNIQUE(ticker, period)
            );
            CREATE TABLE IF NOT EXISTS div_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL, board_date TEXT,
                board_amount REAL, consensus_amount REAL, divergence_pct REAL,
                alerted_at TEXT, UNIQUE(ticker, board_date)
            );
            CREATE TABLE IF NOT EXISTS ir_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL, url TEXT NOT NULL,
                html_hash TEXT NOT NULL, last_changed_at TEXT NOT NULL,
                UNIQUE(ticker, url)
            );
            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL, trade_date TEXT NOT NULL,
                close_price REAL NOT NULL, UNIQUE(ticker, trade_date)
            );
        """)
        await conn.commit()
        yield conn


async def test_upsert_and_screener(db):
    await upsert_report(db, "SBER", "2024-FY", 3_000_000, 600_000, 200_000, 25.0, 10.0, "http://x", "ts")
    await upsert_report(db, "LKOH", "2024-FY", 1_000_000, 150_000, 50_000, 12.0, 5.0, "http://y", "ts")

    rows = await get_screener_rows(db, ebitda_yoy_min=20.0)
    assert len(rows) == 1
    assert rows[0]["ticker"] == "SBER"
    assert rows[0]["ebitda_yoy_pct"] == 25.0


async def test_upsert_idempotent(db):
    await upsert_report(db, "SBER", "2024-FY", 100, 50, 20, 30.0, 10.0, None, "ts")
    await upsert_report(db, "SBER", "2024-FY", 200, 80, 30, 35.0, 15.0, None, "ts2")
    rows = await get_all_reports(db)
    assert len(rows) == 1
    assert rows[0]["ebitda"] == 80  # updated


async def test_div_divergence_alert(db):
    await upsert_div_event(db, "GMKN", "2024-06-01", 800.0, 650.0)
    pending = await get_div_events_pending_alert(db, min_divergence=15.0)
    assert len(pending) == 1
    assert pending[0]["ticker"] == "GMKN"
    assert pending[0]["divergence_pct"] > 15.0

    await mark_alerted(db, "GMKN", "2024-06-01", "ts")
    pending_after = await get_div_events_pending_alert(db, min_divergence=15.0)
    assert len(pending_after) == 0


async def test_div_no_alert_below_threshold(db):
    await upsert_div_event(db, "SBER", "2024-06-01", 50.0, 48.0)  # ~4% divergence
    pending = await get_div_events_pending_alert(db, min_divergence=15.0)
    assert len(pending) == 0
