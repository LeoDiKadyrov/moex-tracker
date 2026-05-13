"""Idea 1: e-disclosure.ru RSS → PDF download → pass to extractor."""
import logging
import tempfile
from pathlib import Path

import aiohttp
import feedparser

logger = logging.getLogger(__name__)

DISCLOSURE_RSS = "https://www.e-disclosure.ru/vse-novosti/novost-rss"
HEADERS = {"User-Agent": "moex-tracker/0.1 (personal research tool)"}


def _ticker_in_text(ticker: str, text: str) -> bool:
    return ticker.upper() in text.upper()


async def fetch_rss_entries(tickers: list[str]) -> list[dict]:
    """Return RSS entries matching any ticker. No download, just metadata."""
    try:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            async with session.get(DISCLOSURE_RSS, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                text = await resp.text()
    except Exception as e:
        logger.warning("disclosure RSS fetch failed: %s", e)
        return []

    feed = feedparser.parse(text)
    results = []
    for entry in feed.entries:
        combined = f"{entry.get('title', '')} {entry.get('summary', '')}"
        for ticker in tickers:
            if _ticker_in_text(ticker, combined):
                results.append({
                    "ticker": ticker,
                    "title": entry.get("title", ""),
                    "link": entry.get("link", ""),
                    "published": entry.get("published", ""),
                })
                break
    return results


async def download_pdf(url: str) -> bytes | None:
    """Download PDF/HTML from disclosure URL. Returns raw bytes or None."""
    try:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                if resp.status != 200:
                    return None
                return await resp.read()
    except Exception as e:
        logger.warning("download failed %s: %s", url, e)
        return None


async def collect_new_disclosures(tickers: list[str], known_urls: set[str]) -> list[dict]:
    """
    Fetch RSS, filter to tickers, skip already-known URLs.
    Returns list of {ticker, title, link, published, pdf_bytes}.
    """
    entries = await fetch_rss_entries(tickers)
    results = []
    for entry in entries:
        if entry["link"] in known_urls:
            continue
        pdf_bytes = await download_pdf(entry["link"])
        results.append({**entry, "pdf_bytes": pdf_bytes})
    return results
