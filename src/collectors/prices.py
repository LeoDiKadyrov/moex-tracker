"""Idea 4 data layer: MOEX ISS price history via public API."""
import logging
from datetime import date, timedelta

import aiohttp

logger = logging.getLogger(__name__)

ISS_HISTORY = (
    "https://iss.moex.com/iss/history/engines/stock/markets/shares"
    "/securities/{ticker}.json?from={from_date}&till={till_date}&start={start}"
)
HEADERS = {"User-Agent": "moex-tracker/0.1 (personal research tool)"}
PAGE_SIZE = 100


async def fetch_price_history(
    ticker: str,
    from_date: date,
    till_date: date,
) -> list[tuple[str, float]]:
    """Return list of (trade_date_str, close_price) for ticker in date range."""
    results = []
    start = 0
    async with aiohttp.ClientSession(headers=HEADERS) as session:
        while True:
            url = ISS_HISTORY.format(
                ticker=ticker,
                from_date=from_date.isoformat(),
                till_date=till_date.isoformat(),
                start=start,
            )
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                    if resp.status != 200:
                        break
                    data = await resp.json(content_type=None)
            except Exception as e:
                logger.warning("ISS price fetch failed %s: %s", ticker, e)
                break

            try:
                history = data["history"]
                cols = history["columns"]
                rows = history["data"]
            except (KeyError, TypeError):
                break

            if not rows:
                break

            date_idx = cols.index("TRADEDATE") if "TRADEDATE" in cols else None
            close_idx = cols.index("CLOSE") if "CLOSE" in cols else None
            if date_idx is None or close_idx is None:
                break

            for row in rows:
                trade_date = row[date_idx]
                close = row[close_idx]
                if trade_date and close is not None:
                    results.append((trade_date, float(close)))

            start += PAGE_SIZE
            if len(rows) < PAGE_SIZE:
                break

    return results


async def fetch_prices_for_tickers(
    tickers: list[str],
    lookback_days: int = 1095,
) -> dict[str, list[tuple[str, float]]]:
    till = date.today()
    frm = till - timedelta(days=lookback_days)
    out = {}
    for ticker in tickers:
        prices = await fetch_price_history(ticker, frm, till)
        out[ticker] = prices
    return out
