"""Idea 2 alerts: send Telegram message via Bot API (no library, just requests)."""
import logging
import os

import aiohttp

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


async def send_alert(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        logger.warning("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set — skipping alert")
        return False

    url = TELEGRAM_API.format(token=token)
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                ok = resp.status == 200
                if not ok:
                    body = await resp.text()
                    logger.warning("Telegram alert failed %s: %s", resp.status, body[:200])
                return ok
    except Exception as e:
        logger.warning("Telegram alert exception: %s", e)
        return False


def format_div_alert(events: list[dict]) -> str:
    lines = ["⚠️ <b>Дивидендная аномалия</b>\n"]
    for e in events:
        lines.append(
            f"<b>{e['ticker']}</b> | дата СД: {e['board_date']}\n"
            f"  Объявлено: {e['board_amount']} руб  |  Консенсус: {e['consensus_amount']} руб\n"
            f"  Расхождение: <b>{e['divergence_pct']:.1f}%</b>"
        )
    return "\n\n".join(lines)


def format_ir_alert(changed: list[dict]) -> str:
    lines = ["📋 <b>IR-страница обновлена</b>\n"]
    for c in changed:
        lines.append(f"<b>{c['ticker']}</b>: {c['url']}")
    return "\n".join(lines)
