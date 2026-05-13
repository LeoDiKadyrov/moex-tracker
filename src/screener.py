"""Idea 3: EBITDA growth screener — SQL filter on reports table."""
from src.db.client import get_screener_rows


async def run_screener(db, ebitda_yoy_min: float = 20.0) -> list[dict]:
    """
    Filter companies with EBITDA YoY >= ebitda_yoy_min%.
    Returns rows sorted by ebitda_yoy_pct desc.
    """
    rows = await get_screener_rows(db, ebitda_yoy_min)
    return rows


def format_screener_table(rows: list[dict]) -> str:
    if not rows:
        return "Нет компаний с EBITDA YoY >= порога."
    lines = ["| Тикер | Период | Выручка (млн) | EBITDA (млн) | EBITDA YoY% | Выручка YoY% |"]
    lines.append("|-|-|-|-|-|-|")
    for r in rows:
        lines.append(
            f"| {r['ticker']} | {r['period']} "
            f"| {_fmt(r['revenue'])} | {_fmt(r['ebitda'])} "
            f"| {_fmt_pct(r['ebitda_yoy_pct'])} | {_fmt_pct(r['revenue_yoy_pct'])} |"
        )
    return "\n".join(lines)


def _fmt(v) -> str:
    if v is None:
        return "—"
    return f"{v:,.0f}"


def _fmt_pct(v) -> str:
    if v is None:
        return "—"
    return f"{v:+.1f}%"
