"""
Fetch live market rates from free public APIs.
- USD/RUB, EUR/RUB: CBR XML (no auth)
- KZT/RUB: CBR XML
- SPY (S&P500 proxy): Yahoo Finance (no auth)
- BTC/USD: CoinGecko (no auth)
"""
import logging
import xml.etree.ElementTree as ET

import aiohttp

logger = logging.getLogger(__name__)

CBR_URL = "https://www.cbr.ru/scripts/XML_daily.asp"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=5d"
COINGECKO_URL = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum&vs_currencies=usd"

HEADERS_BROWSER = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}


async def fetch_cbr_rates() -> dict[str, float]:
    """Returns {USD: float, EUR: float, KZT: float} rates to RUB."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(CBR_URL, timeout=aiohttp.ClientTimeout(total=15)) as r:
                text = await r.text(encoding="windows-1251")
    except Exception as e:
        logger.warning("CBR fetch failed: %s", e)
        return {}

    result = {}
    try:
        root = ET.fromstring(text)
        for valute in root.findall("Valute"):
            char_code = valute.findtext("CharCode", "")
            nominal_text = valute.findtext("Nominal", "1")
            value_text = valute.findtext("Value", "")
            if char_code in ("USD", "EUR", "KZT") and value_text:
                nominal = int(nominal_text)
                value = float(value_text.replace(",", "."))
                result[char_code] = round(value / nominal, 4)
    except Exception as e:
        logger.warning("CBR parse failed: %s", e)
    return result


async def fetch_yahoo_price(symbol: str) -> float | None:
    """Fetch latest close price from Yahoo Finance."""
    url = YAHOO_URL.format(symbol=symbol)
    try:
        async with aiohttp.ClientSession(headers=HEADERS_BROWSER) as s:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    return None
                data = await r.json(content_type=None)
        closes = data["chart"]["result"][0]["indicators"]["quote"][0]["close"]
        closes = [c for c in closes if c is not None]
        return round(closes[-1], 2) if closes else None
    except Exception as e:
        logger.warning("Yahoo %s fetch failed: %s", symbol, e)
        return None


async def fetch_crypto_prices() -> dict[str, float]:
    """Returns {bitcoin: usd_price, ethereum: usd_price}."""
    try:
        async with aiohttp.ClientSession(headers=HEADERS_BROWSER) as s:
            async with s.get(COINGECKO_URL, timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    return {}
                data = await r.json(content_type=None)
        return {
            "BTC": data.get("bitcoin", {}).get("usd"),
            "ETH": data.get("ethereum", {}).get("usd"),
        }
    except Exception as e:
        logger.warning("CoinGecko fetch failed: %s", e)
        return {}


async def fetch_all_rates() -> dict:
    """Fetch everything in parallel-ish (sequential for simplicity)."""
    cbr = await fetch_cbr_rates()
    spy = await fetch_yahoo_price("SPY")
    voo = await fetch_yahoo_price("VOO")
    crypto = await fetch_crypto_prices()
    return {
        "cbr": cbr,
        "SPY": spy,
        "VOO": voo,
        "crypto": crypto,
    }
