"""Idea 6: IR page hash monitoring — detect updates on investor relations pages."""
import hashlib
import logging
from datetime import datetime, timezone

import aiohttp
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)
HEADERS = {"User-Agent": "moex-tracker/0.1 (personal research tool)"}


def _normalize_html(html: str) -> str:
    """Strip scripts/styles/timestamps to reduce noise in hash."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "meta", "head"]):
        tag.decompose()
    return " ".join(soup.get_text().split())


def _content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


async def fetch_ir_hash(url: str) -> str | None:
    try:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                if resp.status != 200:
                    logger.warning("IR page %s returned %s", url, resp.status)
                    return None
                html = await resp.text(errors="replace")
    except Exception as e:
        logger.warning("IR fetch failed %s: %s", url, e)
        return None

    normalized = _normalize_html(html)
    return _content_hash(normalized)


async def check_ir_pages(
    ticker_urls: list[tuple[str, str]],
    db,
) -> list[dict]:
    """
    Check all IR pages. Returns list of {ticker, url, changed} for each page.
    Upserts new hashes into DB.
    """
    from src.db.client import upsert_ir_snapshot

    results = []
    ts = datetime.now(timezone.utc).isoformat()
    for ticker, url in ticker_urls:
        new_hash = await fetch_ir_hash(url)
        if new_hash is None:
            continue
        changed = await upsert_ir_snapshot(db, ticker, url, new_hash, ts)
        results.append({"ticker": ticker, "url": url, "changed": changed})
        if changed:
            logger.info("IR page changed: %s %s", ticker, url)
    return results
