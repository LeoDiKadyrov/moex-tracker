"""
Scrape smart-lab.ru/q/{TICKER}/f/y/ for annual financials.
Fills reports table with real IFRS data — no PDF, no e-disclosure.
"""
import logging
import re

import aiohttp
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

URL_TEMPLATE = "https://smart-lab.ru/q/{ticker}/f/y/"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# Row label → reports field. Checked against multiple sectors.
REVENUE_LABELS = ["Выручка", "Чистый операц доход"]   # industrial / banks
EBITDA_LABELS  = ["EBITDA"]
PROFIT_LABELS  = ["Чистая прибыль"]


def _parse_num(s: str) -> float | None:
    """'1 404' → 1404.0, '3 768' → 3768.0, '' → None."""
    s = s.replace("\xa0", "").replace(" ", "").replace(",", ".")
    if not s or s in ("-", "—"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _yoy(old: float | None, new: float | None) -> float | None:
    if old is None or new is None or old == 0:
        return None
    return round((new - old) / abs(old) * 100, 1)


def _parse_table(html: str) -> dict[str, dict]:
    """
    Returns {year_str: {revenue, ebitda, net_profit, div_per_share}}.
    year_str like "2024".

    Note: smart-lab header row has n cells, data rows have n+1 cells
    (extra icon/chart cell). Offset is computed dynamically.
    """
    soup = BeautifulSoup(html, "html.parser")

    # find year headers row — contains 4-digit years
    year_cols: dict[int, str] = {}  # col_idx_in_header → year_str
    header_cell_count = 0
    for row in soup.select("tr"):
        cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
        year_count = sum(1 for c in cells if re.match(r"^20\d\d$", c))
        if year_count >= 3:
            header_cell_count = len(cells)
            for idx, val in enumerate(cells):
                if re.match(r"^20\d\d$", val):
                    year_cols[idx] = val
            break

    if not year_cols:
        return {}

    result: dict[str, dict] = {y: {} for y in year_cols.values()}

    for row in soup.select("tr"):
        cells = [c.get_text(strip=True) for c in row.find_all(["td", "th"])]
        if not cells:
            continue
        label = cells[0]

        field = None
        if any(label.startswith(l) for l in REVENUE_LABELS):
            field = "revenue"
        elif any(label.startswith(l) for l in EBITDA_LABELS):
            field = "ebitda"
        elif any(label.startswith(l) for l in PROFIT_LABELS):
            field = "net_profit"
        elif label.startswith("Дивиденд,руб"):
            field = "div_per_share"

        if field is None:
            continue

        # detect per-row offset: data rows have extra cells vs header
        offset = max(0, len(cells) - header_cell_count)

        for col_idx, year in year_cols.items():
            data_idx = col_idx + offset
            if data_idx < len(cells):
                val = _parse_num(cells[data_idx])
                if val is not None:
                    result[year][field] = val

    return result


def _compute_reports(by_year: dict[str, dict], ticker: str) -> list[dict]:
    """Convert year-keyed dict into list of report records with YoY."""
    years = sorted(by_year.keys())
    records = []
    for i, year in enumerate(years):
        data = by_year[year]
        prev = by_year.get(years[i - 1], {}) if i > 0 else {}

        records.append({
            "ticker": ticker,
            "period": f"{year}-FY",
            "revenue": data.get("revenue"),
            "ebitda": data.get("ebitda"),
            "net_profit": data.get("net_profit"),
            "ebitda_yoy_pct": _yoy(prev.get("ebitda"), data.get("ebitda")),
            "revenue_yoy_pct": _yoy(prev.get("revenue"), data.get("revenue")),
            "div_per_share": data.get("div_per_share"),
        })
    return records


async def fetch_financials(ticker: str) -> list[dict]:
    """Fetch annual financials for ticker from smart-lab. Returns list of report dicts."""
    url = URL_TEMPLATE.format(ticker=ticker)
    try:
        async with aiohttp.ClientSession(headers=HEADERS) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                if resp.status != 200:
                    logger.warning("smart-lab %s returned %s", ticker, resp.status)
                    return []
                html = await resp.text()
    except Exception as e:
        logger.warning("smart-lab fetch failed %s: %s", ticker, e)
        return []

    by_year = _parse_table(html)
    if not by_year:
        logger.warning("no year data parsed for %s", ticker)
        return []

    return _compute_reports(by_year, ticker)
