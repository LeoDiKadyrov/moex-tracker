"""
MOEX Tracker pipeline orchestrator.
Runs: disclosure collect → PDF extract → dividend check → IR monitor → alerts.
"""
import asyncio
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, str(Path(__file__).parent))

from src.alerts.telegram_alert import format_div_alert, format_ir_alert, send_alert
from src.collectors.disclosure import collect_new_disclosures
from src.collectors.dividends import collect_dividend_events
from src.collectors.ir_monitor import check_ir_pages
from src.collectors.prices import fetch_prices_for_tickers
from src.collectors.smartlab_financials import fetch_financials
from src.db.client import (
    get_div_events_pending_alert,
    init_db,
    mark_alerted,
    upsert_div_event,
    upsert_price,
    upsert_report,
)
from src.extractors.report_extractor import extract_metrics

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def load_tickers() -> list[tuple[str, str, str]]:
    """Return list of (ticker, sector, ir_url)."""
    path = Path(__file__).parent / "config" / "tickers.txt"
    result = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 3:
            result.append((parts[0], parts[1], parts[2]))
    return result


async def run_pipeline():
    await init_db()
    db_path = os.environ.get("MOEX_DB_PATH", "moex.db")
    ticker_rows = load_tickers()
    tickers = [t[0] for t in ticker_rows]
    ticker_ir = [(t[0], t[2]) for t in ticker_rows]

    ts = datetime.now(timezone.utc).isoformat()
    stats = {"reports": 0, "div_events": 0, "ir_changed": 0, "alerts_sent": 0}

    async with aiosqlite.connect(db_path) as db:
        # Step 1: scrape annual financials from smart-lab
        logger.info("fetching financials from smart-lab for %d tickers", len(tickers))
        for ticker in tickers:
            records = await fetch_financials(ticker)
            for r in records:
                if r.get("revenue") is None and r.get("ebitda") is None:
                    continue
                await upsert_report(
                    db,
                    ticker=r["ticker"],
                    period=r["period"],
                    revenue=r.get("revenue"),
                    ebitda=r.get("ebitda"),
                    net_profit=r.get("net_profit"),
                    ebitda_yoy_pct=r.get("ebitda_yoy_pct"),
                    revenue_yoy_pct=r.get("revenue_yoy_pct"),
                    source_url=f"https://smart-lab.ru/q/{ticker}/f/y/",
                    ts=ts,
                )
                stats["reports"] += 1

        # Step 2: collect dividend events + consensus
        logger.info("collecting dividend events")
        div_events = await collect_dividend_events(tickers)
        for ev in div_events:
            await upsert_div_event(db, ev["ticker"], ev["board_date"],
                                   ev["board_amount"], ev.get("consensus_amount"))
        stats["div_events"] = len(div_events)

        # Step 3: send alerts for divergence > 15%
        pending = await get_div_events_pending_alert(db, min_divergence=15.0)
        if pending:
            text = format_div_alert(pending)
            sent = await send_alert(text)
            if sent:
                for ev in pending:
                    await mark_alerted(db, ev["ticker"], ev["board_date"], ts)
                stats["alerts_sent"] += len(pending)

        # Step 4: IR monitoring
        logger.info("checking IR pages")
        ir_results = await check_ir_pages(ticker_ir, db)
        changed_ir = [r for r in ir_results if r["changed"]]
        stats["ir_changed"] = len(changed_ir)
        if changed_ir:
            text = format_ir_alert(changed_ir)
            await send_alert(text)

        # Step 5: refresh price history for backtest
        logger.info("fetching price history")
        prices_by_ticker = await fetch_prices_for_tickers(tickers, lookback_days=365)
        for ticker, prices in prices_by_ticker.items():
            for trade_date, close_price in prices:
                await upsert_price(db, ticker, trade_date, close_price)

    logger.info(
        "pipeline done | reports=%d div_events=%d ir_changed=%d alerts=%d",
        stats["reports"], stats["div_events"],
        stats["ir_changed"], stats["alerts_sent"],
    )
    return stats


if __name__ == "__main__":
    asyncio.run(run_pipeline())
