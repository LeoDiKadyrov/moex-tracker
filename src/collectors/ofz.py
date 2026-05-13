"""Fetch short-term OFZ yields from MOEX ISS public API."""
import logging
from datetime import date, timedelta

import aiohttp

logger = logging.getLogger(__name__)

BOARD_URL = (
    "https://iss.moex.com/iss/engines/stock/markets/bonds/boards/TQOB/securities.json"
    "?iss.meta=off&iss.only=securities"
    "&securities.columns=SECID,SHORTNAME,MATDATE,YIELDATPREVWAPRICE,PREVPRICE"
)
HEADERS = {"User-Agent": "moex-tracker/0.1"}


async def fetch_ofz_yields() -> list[dict]:
    """Return OFZ bonds sorted by maturity with yield data."""
    try:
        async with aiohttp.ClientSession(headers=HEADERS) as s:
            async with s.get(BOARD_URL, timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status != 200:
                    return []
                data = await r.json(content_type=None)
    except Exception as e:
        logger.warning("OFZ fetch failed: %s", e)
        return []

    try:
        cols = data["securities"]["columns"]
        rows = data["securities"]["data"]
    except (KeyError, TypeError):
        return []

    results = []
    today = date.today()
    cutoff = today + timedelta(days=365 * 4)  # show up to 4 years out

    for row in rows:
        item = dict(zip(cols, row))
        maturity_str = item.get("MATDATE") or ""
        yield_val = item.get("YIELDATPREVWAPRICE")

        if not maturity_str or yield_val is None:
            continue
        try:
            maturity = date.fromisoformat(maturity_str)
        except ValueError:
            continue
        if maturity <= today or maturity > cutoff:
            continue

        days_to_maturity = (maturity - today).days
        results.append({
            "secid": item.get("SECID", ""),
            "name": item.get("SHORTNAME", ""),
            "maturity": maturity_str,
            "days": days_to_maturity,
            "yield_pct": round(float(yield_val), 2),
            "price": item.get("PREVPRICE"),
        })

    return sorted(results, key=lambda x: x["days"])
