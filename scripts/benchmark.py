"""
Idea 7: Sector benchmark — EBITDA margin + revenue growth by sector.
Reads reports from DB, groups by sector from config/tickers.txt.
"""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import aiosqlite
from src.db.client import get_all_reports


def load_ticker_sectors(tickers_file: Path) -> dict[str, str]:
    sectors = {}
    for line in tickers_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 2:
            sectors[parts[0]] = parts[1]
    return sectors


def compute_sector_metrics(reports: list[dict], sectors: dict[str, str]) -> dict[str, dict]:
    by_sector: dict[str, list] = {}
    for r in reports:
        sector = sectors.get(r["ticker"], "other")
        by_sector.setdefault(sector, []).append(r)

    result = {}
    for sector, rows in by_sector.items():
        ebitda_margins = []
        rev_growths = []
        for r in rows:
            if r["ebitda"] and r["revenue"] and r["revenue"] > 0:
                ebitda_margins.append(r["ebitda"] / r["revenue"] * 100)
            if r["revenue_yoy_pct"] is not None:
                rev_growths.append(r["revenue_yoy_pct"])
        result[sector] = {
            "n": len(rows),
            "avg_ebitda_margin": round(sum(ebitda_margins) / len(ebitda_margins), 1) if ebitda_margins else None,
            "avg_revenue_growth": round(sum(rev_growths) / len(rev_growths), 1) if rev_growths else None,
        }
    return result


def format_benchmark_table(metrics: dict[str, dict]) -> str:
    if not metrics:
        return "Нет данных для benchmark."
    lines = ["| Сектор | Компаний | EBITDA margin % | Revenue growth % |"]
    lines.append("|-|-|-|-|")
    for sector, m in sorted(metrics.items()):
        em = f"{m['avg_ebitda_margin']:.1f}%" if m["avg_ebitda_margin"] is not None else "—"
        rg = f"{m['avg_revenue_growth']:+.1f}%" if m["avg_revenue_growth"] is not None else "—"
        lines.append(f"| {sector} | {m['n']} | {em} | {rg} |")
    return "\n".join(lines)


async def main():
    db_path = os.environ.get("MOEX_DB_PATH", "moex.db")
    tickers_file = Path(__file__).parent.parent / "config" / "tickers.txt"
    sectors = load_ticker_sectors(tickers_file)

    async with aiosqlite.connect(db_path) as db:
        reports = await get_all_reports(db)

    metrics = compute_sector_metrics(reports, sectors)
    table = format_benchmark_table(metrics)
    print(table)


if __name__ == "__main__":
    asyncio.run(main())
