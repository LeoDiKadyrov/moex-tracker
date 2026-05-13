"""Idea 2: MOEX ISS dividend board data + smart-lab consensus scraping."""
import logging
import re

import aiohttp
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MOEX_DIV_URL = "https://iss.moex.com/iss/securities/{ticker}/dividends.json"
SMARTLAB_DIV_URL = "https://smart-lab.ru/dividends/{ticker}/"
HEADERS = {"User-Agent": "moex-tracker/0.1 (personal research tool)"}


async def fetch_moex_dividends(ticker: str) -> list[dict]:
    """Fetch dividend board decisions from MOEX ISS."""
    url = MOEX_DIV_URL.format(ticker=ticker)
    try:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status != 200:
                    return []
                data = await resp.json(content_type=None)
    except Exception as e:
        logger.warning("MOEX dividends fetch failed %s: %s", ticker, e)
        return []

    try:
        cols = data["dividends"]["columns"]
        rows = data["dividends"]["data"]
    except (KeyError, TypeError):
        return []

    results = []
    for row in rows:
        item = dict(zip(cols, row))
        results.append({
            "ticker": ticker,
            "board_date": item.get("registryclosedate") or item.get("boarddate"),
            "amount": item.get("value"),
            "currency": item.get("currencyid", "RUB"),
        })
    return results


async def fetch_smartlab_consensus(ticker: str) -> float | None:
    """Scrape expected dividend consensus from smart-lab.ru. Returns amount or None."""
    url = SMARTLAB_DIV_URL.format(ticker=ticker)
    try:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status != 200:
                    return None
                html = await resp.text()
    except Exception as e:
        logger.warning("smartlab fetch failed %s: %s", ticker, e)
        return None

    soup = BeautifulSoup(html, "html.parser")
    # smart-lab table: look for "Прогноз" or consensus column
    for row in soup.select("table tr"):
        cells = row.find_all("td")
        if len(cells) >= 3:
            header_text = cells[0].get_text(strip=True).lower()
            if "прогноз" in header_text or "consensus" in header_text or "ожид" in header_text:
                raw = cells[-1].get_text(strip=True)
                m = re.search(r"[\d]+[.,][\d]+|[\d]+", raw)
                if m:
                    try:
                        return float(m.group().replace(",", "."))
                    except ValueError:
                        pass
    return None


async def collect_dividend_events(tickers: list[str]) -> list[dict]:
    """
    Combine MOEX board decisions with smart-lab consensus.
    Returns list of {ticker, board_date, board_amount, consensus_amount, divergence_pct}.
    """
    results = []
    for ticker in tickers:
        moex_divs = await fetch_moex_dividends(ticker)
        consensus = await fetch_smartlab_consensus(ticker)

        for d in moex_divs[-3:]:  # last 3 decisions
            board_amount = d["amount"]
            if board_amount is None:
                continue
            divergence_pct = None
            if consensus and consensus > 0:
                divergence_pct = abs(board_amount - consensus) / consensus * 100
            results.append({
                "ticker": ticker,
                "board_date": d["board_date"],
                "board_amount": board_amount,
                "consensus_amount": consensus,
                "divergence_pct": divergence_pct,
            })
    return results
