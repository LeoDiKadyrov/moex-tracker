"""
FastAPI web server.
GET /screener/growth-ebitda  — EBITDA growth screener
GET /benchmark               — sector benchmark
GET /dividends/alerts        — dividend divergence alerts
GET /backtest/{ticker}       — dividend bounce backtester
GET /savings                 — savings trajectory to 1.8M goal
GET /iis                     — IIS-A tax refund calculator
GET /ofz                     — live OFZ yield monitor
GET /allocator               — portfolio allocator (RUB + USD via Freedom KZ)
GET /rates                   — live rates: USD/RUB, KZT/RUB, SPY, BTC
"""
import math
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import aiosqlite
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse

from scripts.benchmark import compute_sector_metrics, format_benchmark_table, load_ticker_sectors
from src.backtest.divbounce import run_divbounce
from src.collectors.market_rates import fetch_all_rates
from src.collectors.ofz import fetch_ofz_yields
from src.db.client import get_div_events_pending_alert, get_price_history, get_screener_rows, init_db
from src.screener import format_screener_table

app = FastAPI(title="MOEX Tracker")

HINT = '<p class="hint">{}</p>'
CSS_HINT = ".hint{background:#f8f9fa;border-left:3px solid #0066cc;padding:.6rem 1rem;margin:1rem 0;font-size:.9rem;color:#444}"


def _db_path() -> str:
    return os.environ.get("MOEX_DB_PATH", "moex.db")


@app.on_event("startup")
async def startup():
    await init_db()


@app.get("/screener/growth-ebitda", response_class=HTMLResponse)
async def screener(ebitda_yoy_min: float = Query(default=20.0)):
    async with aiosqlite.connect(_db_path()) as db:
        rows = await get_screener_rows(db, ebitda_yoy_min)
    hint = HINT.format(
        f"Компании с ростом EBITDA год-к-году ≥ {ebitda_yoy_min:.0f}%. "
        "EBITDA — прибыль до вычета налогов, процентов и амортизации: "
        "показывает операционную мощность бизнеса вне зависимости от структуры капитала. "
        "Рост EBITDA &gt;20% говорит об ускорении бизнеса. "
        "Смотри в связке с выручкой: если выручка растёт медленнее EBITDA — компания режет издержки, "
        "а не органически расширяется. Данные: smart-lab МСФО, млрд руб."
    )
    table_md = format_screener_table(rows)
    return _md_page(
        f"EBITDA Growth Screener (≥{ebitda_yoy_min:.0f}% YoY)",
        hint + "\n" + table_md,
    )


@app.get("/benchmark", response_class=HTMLResponse)
async def benchmark():
    tickers_file = Path(__file__).parent.parent / "config" / "tickers.txt"
    sectors = load_ticker_sectors(tickers_file)
    async with aiosqlite.connect(_db_path()) as db:
        from src.db.client import get_all_reports
        reports = await get_all_reports(db)
    metrics = compute_sector_metrics(reports, sectors)
    table_md = format_benchmark_table(metrics)
    hint = HINT.format(
        "Средние показатели по секторам на основе МСФО-отчётов. "
        "<b>EBITDA margin</b> = EBITDA / Выручка: сколько копеек операционной прибыли с каждого рубля выручки. "
        "Металлурги и телеком исторически &gt;35% — капиталоёмкие, но стабильные. "
        "Ритейл &lt;10% — тонкая маржа, конкурентная среда. "
        "<b>Revenue growth</b> — среднегодовой рост выручки по всем периодам в базе. "
        "Ecommerce/tech выше 40% = рынок ещё не насыщен."
    )
    return _md_page("Sector Benchmark", hint + "\n" + table_md)


@app.get("/dividends/alerts", response_class=HTMLResponse)
async def div_alerts(min_divergence: float = Query(default=15.0)):
    async with aiosqlite.connect(_db_path()) as db:
        events = await get_div_events_pending_alert(db, min_divergence)
    hint = HINT.format(
        f"Дивидендные аномалии: расхождение между решением Совета директоров и рыночным консенсусом &gt;{min_divergence:.0f}%. "
        "Если объявлено больше консенсуса — рынок недооценил щедрость, часто даёт краткосрочный разгон цены. "
        "Если меньше — возможна фиксация. Консенсус берётся с smart-lab.ru (данные могут отсутствовать)."
    )
    if not events:
        return _md_page("Dividend Alerts", hint + "\nНет аномалий — либо данные консенсуса недоступны.")
    lines = ["| Тикер | Дата СД | Объявлено, руб | Консенсус, руб | Расхождение |", "|-|-|-|-|-|"]
    for e in events:
        lines.append(
            f"| {e['ticker']} | {e['board_date']} | {e['board_amount']} "
            f"| {e['consensus_amount'] or '—'} | {e['divergence_pct']:.1f}% |"
        )
    return _md_page("Dividend Alerts", hint + "\n" + "\n".join(lines))


@app.get("/backtest/{ticker}", response_class=HTMLResponse)
async def backtest(
    ticker: str,
    buy_offset: int = Query(default=-30),
    sell_offset: int = Query(default=5),
):
    async with aiosqlite.connect(_db_path()) as db:
        prices = await get_price_history(db, ticker.upper())
        cursor = await db.execute(
            "SELECT board_date, board_amount FROM div_events WHERE ticker=? ORDER BY board_date",
            (ticker.upper(),),
        )
        div_rows = await cursor.fetchall()

    div_events = [{"board_date": r[0], "board_amount": r[1]} for r in div_rows]
    result = run_divbounce(ticker.upper(), div_events, prices, buy_offset, sell_offset)

    strategy_hint = HINT.format(
        f"<b>Стратегия дивидендного разворота:</b> покупка за {abs(buy_offset)} дней до даты отсечки (Т{buy_offset}), "
        f"продажа через {sell_offset} дней после (Т+{sell_offset}). "
        "Логика: перед отсечкой рынок часто разгоняет акцию в ожидании дивиденда, "
        "в день отсечки цена падает примерно на размер дивиденда (гэп-даун), "
        "потом частично восстанавливается. "
        "Доход% = только изменение цены, без учёта самого дивиденда."
    )

    if result.n_trades == 0:
        verdict = "Недостаточно данных — нет исторических цен на периоды вокруг дат отсечки."
        return _md_page(f"Backtest — {ticker.upper()}", strategy_hint + f"\n{verdict}")

    # verdict block
    if result.avg_return_pct > 1.0 and result.win_rate >= 0.6 and result.n_trades >= 3:
        verdict_text = "✅ Стратегия исторически работает на этом тикере — есть смысл рассматривать позицию."
    elif result.avg_return_pct < -1.0:
        verdict_text = "❌ Гэп-даун исторически больше предотсечного ралли — стратегия убыточна."
    elif result.n_trades < 3:
        verdict_text = f"⚠️ Мало сделок ({result.n_trades}) — вывод ненадёжен. Нужно ≥3 для статистики."
    else:
        verdict_text = "➖ Нейтрально — дивиденд скорее всего уже в цене, edge минимален."

    summary_hint = HINT.format(
        f"{verdict_text} | "
        f"<b>avg</b> = среднее изменение цены за сделку, "
        f"<b>win</b> = доля прибыльных сделок, "
        f"<b>max_dd</b> = максимальная просадка накопленным итогом."
    )

    # trade table with explanations
    trade_lines = [
        "| Дата отсечки | Куплено (Т{buy}) | Продано (Т+{sell}) | Цена покупки | Цена продажи | Дивиденд | Доход% | Итог |".format(
            buy=buy_offset, sell=sell_offset
        ),
        "|-|-|-|-|-|-|-|-|",
    ]
    for t in result.trades:
        if t.return_pct > 1.0:
            verdict_icon = "✅"
        elif t.return_pct < -1.0:
            verdict_icon = "❌"
        else:
            verdict_icon = "➖"
        trade_lines.append(
            f"| {t.ex_div_date} | {t.buy_date} | {t.sell_date} "
            f"| {t.buy_price:.2f} | {t.sell_price:.2f} "
            f"| {t.dividend:.2f} руб | {t.return_pct:+.2f}% | {verdict_icon} |"
        )

    trade_hint = HINT.format(
        "Дивиденд — размер выплаты за акцию (из реестра СД). "
        "Доход% считается только как (цена продажи − цена покупки) / цена покупки × 100. "
        "Сам дивиденд не включён — он придёт отдельно на брокерский счёт, если держать акцию через отсечку. "
        "Т.е. реальный итог = Доход% + дивидендная доходность."
    )

    content = (
        strategy_hint + "\n"
        + f"**{result.ticker}** ({result.n_trades} сделок): "
        + f"avg={result.avg_return_pct:+.2f}% | win={result.win_rate:.0%} | max_dd={result.max_drawdown_pct:.2f}%"
        + "\n" + summary_hint
        + "\n" + "\n".join(trade_lines)
        + "\n" + trade_hint
    )
    return _md_page(f"Backtest — {ticker.upper()}", content)


@app.get("/savings", response_class=HTMLResponse)
async def savings(
    current: float = Query(default=0),
    monthly: float = Query(default=100_000),
    yield_pct: float = Query(default=17.0),
    target: float = Query(default=1_800_000),
):
    monthly_rate = yield_pct / 100 / 12
    rows = []
    balance = current
    months_to_goal = None
    for m in range(1, 37):
        balance = balance * (1 + monthly_rate) + monthly
        future_month = _add_months(date(date.today().year, date.today().month, 1), m)
        pct = min(balance / target * 100, 100)
        bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
        if balance >= target and months_to_goal is None:
            months_to_goal = m
        rows.append({
            "month": future_month.strftime("%Y-%m"),
            "balance": balance,
            "pct": pct,
            "bar": bar,
            "done": balance >= target,
        })

    if months_to_goal:
        goal_date = _add_months(date.today(), months_to_goal)
        verdict = HINT.format(
            f"✅ Цель <b>{target:,.0f} руб</b> достигается через <b>{months_to_goal} мес</b> "
            f"({goal_date.strftime('%B %Y')}) при доходности {yield_pct}% годовых."
        )
    else:
        shortfall = target - rows[-1]["balance"]
        verdict = HINT.format(
            f"⚠️ За 36 месяцев не хватает <b>{shortfall:,.0f} руб</b>. Увеличь ежемесячный взнос или доходность."
        )

    iis_hint = HINT.format(
        f"💡 ИИС-А x2 даёт ~104 000 руб/год бесплатно (13% возврат НДФЛ). "
        f'<a href="/iis">Посчитать точно →</a>'
    )

    form_html = f"""
<form method="get" action="/savings" style="background:#f8f9fa;padding:1rem;border-radius:6px;margin:1rem 0;display:grid;grid-template-columns:1fr 1fr;gap:.6rem 1.5rem">
  <label style="font-size:.9rem">Есть сейчас, руб
    <input type="number" name="current" value="{int(current)}" step="10000"
      style="display:block;width:100%;margin-top:.2rem;padding:.4rem;border:1px solid #ccc;border-radius:4px;font-size:1rem">
  </label>
  <label style="font-size:.9rem">Откладываю в месяц, руб
    <input type="number" name="monthly" value="{int(monthly)}" step="5000"
      style="display:block;width:100%;margin-top:.2rem;padding:.4rem;border:1px solid #ccc;border-radius:4px;font-size:1rem">
  </label>
  <label style="font-size:.9rem">Доходность, % годовых
    <input type="number" name="yield_pct" value="{yield_pct}" step="0.5" min="0" max="50"
      style="display:block;width:100%;margin-top:.2rem;padding:.4rem;border:1px solid #ccc;border-radius:4px;font-size:1rem">
  </label>
  <label style="font-size:.9rem">Цель, руб
    <input type="number" name="target" value="{int(target)}" step="100000"
      style="display:block;width:100%;margin-top:.2rem;padding:.4rem;border:1px solid #ccc;border-radius:4px;font-size:1rem">
  </label>
  <div style="grid-column:1/-1"><input type="submit" value="Пересчитать" style="background:#0066cc;color:white;border:none;padding:.5rem 1.5rem;border-radius:4px;font-size:1rem;cursor:pointer;width:auto"></div>
</form>
"""

    table_lines = ["| Месяц | Накопления | Прогресс | % |", "|-|-|-|-|"]
    for r in rows:
        mark = " ✅" if r["done"] else ""
        table_lines.append(
            f"| {r['month']}{mark} | {r['balance']:,.0f} руб "
            f"| {r['bar']} | {r['pct']:.0f}% |"
        )

    content = form_html + verdict + iis_hint + "\n" + "\n".join(table_lines)
    return _md_page(
        f"Накопления к {target:,.0f} руб",
        content,
    )


@app.get("/iis", response_class=HTMLResponse)
async def iis_calc(
    salary1: float = Query(default=150_000, description="Зарплата 1, руб/мес"),
    salary2: float = Query(default=250_000, description="Зарплата 2, руб/мес"),
    contribution: float = Query(default=400_000, description="Взнос на ИИС за год, руб"),
):
    hint = HINT.format(
        "ИИС тип А (вычет на взнос): возвращает 13% от суммы взноса, но не более уплаченного НДФЛ. "
        "Лимит вычета — 400 000 руб/год → максимум 52 000 руб возврата. "
        "Деньги блокируются на 3 года (если закрыть раньше — придётся вернуть вычет). "
        "Открыть может каждый налоговый резидент РФ. Параметры: <b>?salary1=&amp;salary2=&amp;contribution=</b>"
    )

    rows = []
    total_refund_3y = 0
    for label, salary in [("Арыстан", salary1), ("Жена", salary2)]:
        annual_income = salary * 12
        ndfl_paid = annual_income * 0.13
        effective_contribution = min(contribution, 400_000)
        refund = min(effective_contribution * 0.13, ndfl_paid)
        total_refund_3y += refund * 3
        rows.append({
            "person": label,
            "salary": salary,
            "ndfl": ndfl_paid,
            "contribution": effective_contribution,
            "refund": refund,
        })

    verdict = HINT.format(
        f"💰 За 3 года два ИИС дадут <b>{total_refund_3y:,.0f} руб</b> чистыми от государства. "
        f"Это {total_refund_3y / 36:,.0f} руб/мес эффективно без риска. "
        f"Инструмент для денег на ИИС: LQDT или короткие ОФЗ — "
        f'доходность + вычет = эффективная ставка выше рыночной. <a href="/ofz">Доходности ОФЗ →</a>'
    )

    table_lines = [
        "| Счёт | Зарплата/мес | НДФЛ/год | Взнос на ИИС | Возврат/год |",
        "|-|-|-|-|-|",
    ]
    for r in rows:
        table_lines.append(
            f"| {r['person']} | {r['salary']:,.0f} | {r['ndfl']:,.0f} "
            f"| {r['contribution']:,.0f} | **{r['refund']:,.0f}** |"
        )
    total_annual = sum(r["refund"] for r in rows)
    table_lines.append(f"| **Итого/год** | — | — | — | **{total_annual:,.0f}** |")

    content = hint + verdict + "\n" + "\n".join(table_lines)
    return _md_page("ИИС-А Калькулятор", content)


@app.get("/ofz", response_class=HTMLResponse)
async def ofz_yields():
    hint = HINT.format(
        "Текущие доходности ОФЗ (государственных облигаций РФ) с MOEX. "
        "Показаны бумаги со сроком до 4 лет, отсортированы по дате погашения. "
        "<b>Yield%</b> = доходность к погашению по цене последней сделки. "
        "Для подушки безопасности подходят бумаги с погашением до конца 2027 — "
        "фиксируешь ставку и в нужный момент получаешь деньги без рыночного риска."
    )
    bonds = await fetch_ofz_yields()

    if not bonds:
        return _md_page("ОФЗ — Доходности", hint + "\nДанные недоступны.")

    # highlight best short-term (< 1 year) and medium (1-2 years)
    short = [b for b in bonds if b["days"] < 366]
    medium = [b for b in bonds if 366 <= b["days"] < 731]
    target_bonds = [b for b in bonds if b["days"] < 600]  # before end 2027 roughly

    best_short = max(short, key=lambda x: x["yield_pct"]) if short else None
    best_medium = max(medium, key=lambda x: x["yield_pct"]) if medium else None

    picks = []
    if best_short:
        picks.append(f"<b>До 1 года:</b> {best_short['secid']} ({best_short['name']}) — {best_short['yield_pct']}% к {best_short['maturity']}")
    if best_medium:
        picks.append(f"<b>1–2 года:</b> {best_medium['secid']} ({best_medium['name']}) — {best_medium['yield_pct']}% к {best_medium['maturity']}")
    picks_hint = HINT.format(" &nbsp;|&nbsp; ".join(picks)) if picks else ""

    table_lines = ["| SECID | Название | Погашение | Дней | Доходность% |", "|-|-|-|-|-|"]
    for b in bonds[:30]:
        highlight = "**" if b["days"] < 600 else ""
        table_lines.append(
            f"| {highlight}{b['secid']}{highlight} | {b['name']} "
            f"| {b['maturity']} | {b['days']} | {highlight}{b['yield_pct']}%{highlight} |"
        )

    content = hint + picks_hint + "\n" + "\n".join(table_lines)
    return _md_page("ОФЗ — Доходности", content)


@app.get("/allocator", response_class=HTMLResponse)
async def allocator(
    amount: float = Query(default=1_800_000, description="Сумма для размещения, руб"),
    usd_rub: float = Query(default=0.0, description="Курс USD/RUB (0 = загрузить с ЦБ)"),
):
    hint = HINT.format(
        "Аллокатор показывает три сценария размещения для достижения 1.8M. "
        "Параметр <b>?amount=</b> — сколько уже есть или сколько аллоцировать. "
        "Сценарий B и C используют Freedom Finance (Казахстан) для доступа к S&amp;P500 без санкционных ограничений."
    )

    # get USD rate if not provided
    if usd_rub <= 0:
        rates = await fetch_all_rates()
        usd_rub = rates.get("cbr", {}).get("USD", 85.0)

    scenarios = [
        {
            "name": "A — Консервативный (всё RUB)",
            "desc": "100% LQDT/ОФЗ. Доходность ~17% годовых. Нет валютного риска, нет валютного хеджа.",
            "yield_rub": 17.0,
            "yield_usd": 0.0,
            "rub_pct": 1.0,
        },
        {
            "name": "B — Сбалансированный (RUB + USD)",
            "desc": "60% LQDT/ОФЗ + 40% S&P500 ETF (VOO) через Freedom KZ. Валютный хедж против девальвации RUB.",
            "yield_rub": 17.0,
            "yield_usd": 11.0,
            "rub_pct": 0.6,
        },
        {
            "name": "C — Рост (больше USD)",
            "desc": "30% LQDT + 70% S&P500. Выше потенциал, выше волатильность. Подходит если горизонт 3+ лет.",
            "yield_rub": 17.0,
            "yield_usd": 11.0,
            "rub_pct": 0.3,
        },
    ]

    target = 1_800_000.0
    months = 19  # until end 2027

    table_lines = [
        "| Сценарий | RUB часть | USD часть | Прогноз через 19 мес | Итог |",
        "|-|-|-|-|-|",
    ]
    for sc in scenarios:
        rub_amt = amount * sc["rub_pct"]
        usd_amt = amount * (1 - sc["rub_pct"])
        usd_in_dollars = usd_amt / usd_rub

        rub_final = rub_amt * ((1 + sc["yield_rub"] / 100) ** (months / 12))
        usd_final_dollars = usd_in_dollars * ((1 + sc["yield_usd"] / 100) ** (months / 12))
        usd_final_rub = usd_final_dollars * usd_rub  # assume same rate (conservative)
        total_rub = rub_final + usd_final_rub

        verdict = "✅" if total_rub >= target else f"⚠️ -{(target - total_rub):,.0f}"
        table_lines.append(
            f"| {sc['name']} | {rub_amt:,.0f} руб | ${usd_in_dollars:,.0f} "
            f"| {total_rub:,.0f} руб | {verdict} |"
        )

    desc_lines = ["\n**Описание сценариев:**"]
    for sc in scenarios:
        desc_lines.append(f"- **{sc['name']}**: {sc['desc']}")

    rates_hint = HINT.format(
        f"Курс USD/RUB: {usd_rub:.1f} (ЦБ РФ). "
        f"Доходность S&amp;P500: историческая ~11% USD годовых. "
        f"Доходность LQDT: ~17% RUB (текущий уровень ставки ЦБ). "
        f'Актуальные доходности ОФЗ: <a href="/ofz">→</a>'
    )

    content = hint + rates_hint + "\n" + "\n".join(table_lines) + "\n".join(desc_lines)
    return _md_page(f"Портфельный аллокатор — {amount:,.0f} руб", content)


@app.get("/rates", response_class=HTMLResponse)
async def market_rates():
    hint = HINT.format(
        "Живые рыночные ставки. USD/RUB и KZT/RUB — ЦБ РФ. "
        "SPY/VOO — Yahoo Finance (S&amp;P500 ETF, доступны через Freedom Finance Казахстан). "
        "BTC/ETH — CoinGecko. Страница информационная: котировки не для торговли подушкой."
    )
    data = await fetch_all_rates()
    cbr = data.get("cbr", {})
    spy = data.get("SPY")
    voo = data.get("VOO")
    crypto = data.get("crypto", {})

    usd = cbr.get("USD")
    eur = cbr.get("EUR")
    kzt = cbr.get("KZT")

    rows = []
    if usd:
        rows.append(("USD/RUB", f"{usd:.2f}", "ЦБ РФ", "Базовый курс для конвертации накоплений"))
    if eur:
        rows.append(("EUR/RUB", f"{eur:.2f}", "ЦБ РФ", ""))
    if kzt:
        rows.append(("KZT/RUB", f"{kzt:.4f}", "ЦБ РФ", f"1 руб = {1/kzt:.1f} тенге"))
    if spy:
        rows.append(("SPY (S&P500)", f"${spy:.2f}", "Yahoo Finance", "Доступен через Freedom KZ"))
    if voo:
        rows.append(("VOO (S&P500)", f"${voo:.2f}", "Yahoo Finance", "Vanguard, низкая комиссия 0.03%"))
    if crypto.get("BTC"):
        rows.append(("BTC/USD", f"${crypto['BTC']:,.0f}", "CoinGecko", "Волатильность ~50%/год — не для подушки"))
    if crypto.get("ETH"):
        rows.append(("ETH/USD", f"${crypto['ETH']:,.0f}", "CoinGecko", ""))

    if not rows:
        return _md_page("Рыночные ставки", hint + "\nДанные временно недоступны.")

    table_lines = ["| Инструмент | Цена | Источник | Заметка |", "|-|-|-|-|"]
    for r in rows:
        table_lines.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} |")

    kzt_hint = ""
    if usd and kzt:
        usd_in_kzt = usd / kzt
        kzt_hint = HINT.format(
            f"1 USD = {usd_in_kzt:.1f} KZT (через кросс ЦБ). "
            f"1.8M RUB = ${1_800_000 / usd:.0f} USD = {1_800_000 / kzt:,.0f} KZT."
        )

    content = hint + kzt_hint + "\n" + "\n".join(table_lines)
    return _md_page("Рыночные ставки", content)


def _add_months(d: date, months: int) -> date:
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    import calendar
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


@app.get("/", response_class=HTMLResponse)
async def index():
    tickers_file = Path(__file__).parent.parent / "config" / "tickers.txt"
    tickers = []
    for line in tickers_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            parts = [p.strip() for p in line.split("|")]
            if parts:
                tickers.append(parts[0])

    finance_tools = [
        ('<a href="/savings">Накопления к 1.8M</a>',
         "Трекер прогресса — сколько осталось, когда достигнешь цели"),
        ('<a href="/iis">ИИС-А Калькулятор</a>',
         "104 000 руб/год бесплатно от государства — считает возврат 13% по двум счетам"),
        ('<a href="/ofz">ОФЗ Доходности</a>',
         "Текущие ставки по гособлигациям РФ — куда класть рублёвую часть"),
        ('<a href="/allocator">Аллокатор</a>',
         "RUB (LQDT/ОФЗ) vs USD (S&P500 через Freedom KZ) — три сценария с прогнозом"),
        ('<a href="/rates">Курсы и котировки</a>',
         "USD/RUB, KZT/RUB (ЦБ), SPY/VOO, BTC/ETH — живые данные"),
    ]
    market_tools = [
        ('<a href="/screener/growth-ebitda">EBITDA Screener</a>',
         "Компании с ростом EBITDA >20% YoY"),
        ('<a href="/benchmark">Sector Benchmark</a>',
         "EBITDA-маржа и рост выручки по секторам"),
        ('<a href="/dividends/alerts">Dividend Alerts</a>',
         "Расхождение дивиденда с консенсусом >15%"),
    ]

    def _rows(tools):
        return "\n".join(
            f'<tr><td>{link}</td><td style="color:#666;font-size:.9rem">{desc}</td></tr>'
            for link, desc in tools
        )

    backtest_links = " &nbsp; ".join(f'<a href="/backtest/{t}">{t}</a>' for t in tickers)

    body_html = f"""
<h2 style="margin-top:0;font-size:1rem;color:#555">💰 Личные финансы — цель 1.8M к 2027</h2>
<table><tbody>{_rows(finance_tools)}</tbody></table>
<h2 style="margin-top:1.5rem;font-size:1rem;color:#555">📊 Анализ рынка MOEX</h2>
<table><tbody>{_rows(market_tools)}</tbody></table>
<h2 style="margin-top:1.5rem;font-size:1rem;color:#555">📉 Бэктест дивидендной стратегии (buy T-30 / sell T+5)</h2>
<p style="color:#666;font-size:.85rem;margin:.3rem 0 .7rem">
Спойлер: на MOEX не работает — гэп-даун поглощает ралли. Полезно как контрпример.
</p>
<p>{backtest_links}</p>
"""
    return _raw_page("MOEX Tracker", body_html, is_root=True)


NAV_HTML = (
    '<nav style="margin-bottom:1.5rem;padding:.5rem 0;border-bottom:1px solid #ddd;font-size:.9rem">'
    '<a href="/" style="margin-right:1rem">← Главная</a>'
    '<a href="/savings" style="margin-right:1rem">Накопления</a>'
    '<a href="/iis" style="margin-right:1rem">ИИС-А</a>'
    '<a href="/ofz" style="margin-right:1rem">ОФЗ</a>'
    '<a href="/allocator" style="margin-right:1rem">Аллокатор</a>'
    '<a href="/rates" style="margin-right:1rem">Курсы</a>'
    '<a href="/screener/growth-ebitda" style="margin-right:1rem">Screener</a>'
    '<a href="/benchmark" style="margin-right:1rem">Benchmark</a>'
    '<a href="http://localhost:8000" style="margin-right:1rem;color:#1a73e8">📰 Дайджест</a>'
    '</nav>'
)

BASE_CSS = """
body{font-family:sans-serif;max-width:960px;margin:2rem auto;padding:0 1rem}
table{border-collapse:collapse;width:100%}
td,th{border:1px solid #ccc;padding:.4rem .7rem}
th{background:#f0f0f0}
nav a{color:#0066cc;text-decoration:none}
nav a:hover{text-decoration:underline}
h2{margin-top:1.5rem}
""" + CSS_HINT.replace(".hint", ".hint")


def _raw_page(title: str, body_html: str, is_root: bool = False) -> str:
    nav = "" if is_root else NAV_HTML
    return f"""<!doctype html><html><head>
<meta charset="utf-8"><title>{title}</title>
<style>{BASE_CSS}</style>
</head><body>{nav}<h1>{title}</h1>{body_html}</body></html>"""


def _md_page(title: str, content: str, is_root: bool = False) -> str:
    import re

    # pass-through raw HTML blocks (lines starting with <)
    html_lines = []
    md_lines = []

    def flush_md():
        if not md_lines:
            return
        chunk = "\n".join(md_lines)
        md_lines.clear()
        # bold
        chunk = re.sub(r"\*\*(.*?)\*\*", r"<strong>\1</strong>", chunk)
        lines = chunk.split("\n")
        out = []
        in_table = False
        for line in lines:
            if "|" in line and line.strip().startswith("|"):
                if not in_table:
                    out.append("<table><tbody>")
                    in_table = True
                if re.match(r"^\|[-| ]+\|$", line.strip()):
                    continue
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                row = "".join(f"<td>{c}</td>" for c in cells)
                out.append(f"<tr>{row}</tr>")
            else:
                if in_table:
                    out.append("</tbody></table>")
                    in_table = False
                out.append(f"<p>{line}</p>" if line.strip() else "")
        if in_table:
            out.append("</tbody></table>")
        html_lines.extend(out)

    for line in content.split("\n"):
        if line.strip().startswith("<"):
            flush_md()
            html_lines.append(line)
        else:
            md_lines.append(line)
    flush_md()

    body = "\n".join(html_lines)
    return _raw_page(title, body, is_root=is_root)
