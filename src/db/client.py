import aiosqlite
import os
from pathlib import Path


def _db_path() -> str:
    return os.environ.get("MOEX_DB_PATH", str(Path(__file__).parent.parent.parent / "moex.db"))


async def init_db():
    async with aiosqlite.connect(_db_path()) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                period TEXT NOT NULL,
                revenue REAL,
                ebitda REAL,
                net_profit REAL,
                ebitda_yoy_pct REAL,
                revenue_yoy_pct REAL,
                source_url TEXT,
                ts TEXT NOT NULL,
                UNIQUE(ticker, period)
            );

            CREATE TABLE IF NOT EXISTS div_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                board_date TEXT,
                board_amount REAL,
                consensus_amount REAL,
                divergence_pct REAL,
                alerted_at TEXT,
                UNIQUE(ticker, board_date)
            );

            CREATE TABLE IF NOT EXISTS ir_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                url TEXT NOT NULL,
                html_hash TEXT NOT NULL,
                last_changed_at TEXT NOT NULL,
                UNIQUE(ticker, url)
            );

            CREATE TABLE IF NOT EXISTS price_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                close_price REAL NOT NULL,
                UNIQUE(ticker, trade_date)
            );
        """)
        await db.commit()


async def upsert_report(db, ticker, period, revenue, ebitda, net_profit,
                        ebitda_yoy_pct, revenue_yoy_pct, source_url, ts):
    await db.execute("""
        INSERT INTO reports (ticker, period, revenue, ebitda, net_profit,
            ebitda_yoy_pct, revenue_yoy_pct, source_url, ts)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(ticker, period) DO UPDATE SET
            revenue=excluded.revenue,
            ebitda=excluded.ebitda,
            net_profit=excluded.net_profit,
            ebitda_yoy_pct=excluded.ebitda_yoy_pct,
            revenue_yoy_pct=excluded.revenue_yoy_pct,
            ts=excluded.ts
    """, (ticker, period, revenue, ebitda, net_profit,
          ebitda_yoy_pct, revenue_yoy_pct, source_url, ts))
    await db.commit()


async def upsert_div_event(db, ticker, board_date, board_amount, consensus_amount=None):
    divergence_pct = None
    if consensus_amount and board_amount and consensus_amount > 0:
        divergence_pct = abs(board_amount - consensus_amount) / consensus_amount * 100
    await db.execute("""
        INSERT INTO div_events (ticker, board_date, board_amount, consensus_amount, divergence_pct)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(ticker, board_date) DO UPDATE SET
            board_amount=excluded.board_amount,
            consensus_amount=excluded.consensus_amount,
            divergence_pct=excluded.divergence_pct
    """, (ticker, board_date, board_amount, consensus_amount, divergence_pct))
    await db.commit()


async def upsert_ir_snapshot(db, ticker, url, html_hash, ts):
    cursor = await db.execute(
        "SELECT html_hash FROM ir_snapshots WHERE ticker=? AND url=?", (ticker, url)
    )
    row = await cursor.fetchone()
    changed = row is None or row[0] != html_hash
    await db.execute("""
        INSERT INTO ir_snapshots (ticker, url, html_hash, last_changed_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(ticker, url) DO UPDATE SET
            html_hash=excluded.html_hash,
            last_changed_at=CASE WHEN html_hash != excluded.html_hash
                THEN excluded.last_changed_at ELSE last_changed_at END
    """, (ticker, url, html_hash, ts))
    await db.commit()
    return changed


async def upsert_price(db, ticker, trade_date, close_price):
    await db.execute("""
        INSERT OR IGNORE INTO price_history (ticker, trade_date, close_price)
        VALUES (?, ?, ?)
    """, (ticker, trade_date, close_price))
    await db.commit()


async def get_screener_rows(db, ebitda_yoy_min=20.0):
    cursor = await db.execute("""
        SELECT ticker, period, revenue, ebitda, net_profit, ebitda_yoy_pct, revenue_yoy_pct
        FROM reports
        WHERE ebitda_yoy_pct >= ?
        ORDER BY ebitda_yoy_pct DESC
    """, (ebitda_yoy_min,))
    cols = ["ticker", "period", "revenue", "ebitda", "net_profit", "ebitda_yoy_pct", "revenue_yoy_pct"]
    return [dict(zip(cols, row)) for row in await cursor.fetchall()]


async def get_price_history(db, ticker):
    cursor = await db.execute("""
        SELECT trade_date, close_price FROM price_history
        WHERE ticker=? ORDER BY trade_date ASC
    """, (ticker,))
    return await cursor.fetchall()


async def get_div_events_pending_alert(db, min_divergence=15.0):
    cursor = await db.execute("""
        SELECT ticker, board_date, board_amount, consensus_amount, divergence_pct
        FROM div_events
        WHERE divergence_pct >= ? AND alerted_at IS NULL
        ORDER BY divergence_pct DESC
    """, (min_divergence,))
    cols = ["ticker", "board_date", "board_amount", "consensus_amount", "divergence_pct"]
    return [dict(zip(cols, row)) for row in await cursor.fetchall()]


async def mark_alerted(db, ticker, board_date, ts):
    await db.execute(
        "UPDATE div_events SET alerted_at=? WHERE ticker=? AND board_date=?",
        (ts, ticker, board_date)
    )
    await db.commit()


async def get_all_reports(db):
    cursor = await db.execute("""
        SELECT ticker, period, revenue, ebitda, net_profit, ebitda_yoy_pct, revenue_yoy_pct
        FROM reports ORDER BY ticker, period
    """)
    cols = ["ticker", "period", "revenue", "ebitda", "net_profit", "ebitda_yoy_pct", "revenue_yoy_pct"]
    return [dict(zip(cols, row)) for row in await cursor.fetchall()]
