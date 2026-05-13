---
project: moex_tracker
status: active
domain: finance
created: 2026-05-13
last_touched: 2026-05-13
---

# moex_tracker

## What

MOEX financial dashboard + personal finance planning tools. Collects annual IFRS financials from smart-lab.ru, price history and OFZ yields from MOEX ISS public API, runs dividend bounce backtests across 20 Russian blue-chip tickers. Personal finance layer: IIS-A tax refund calculator, savings trajectory tracker, portfolio allocator (RUB LQDT/OFZ + USD S&P500 via Freedom Finance Kazakhstan), live CBR/Yahoo Finance/CoinGecko rates.

FastAPI web UI on port 8001, cross-linked with autorss_feed digest (port 8000). Pipeline runs daily via Windows Task Scheduler at 08:00. GitHub: LeoDiKadyrov/moex-tracker.

## Goal

Build 1.8M RUB safety cushion by end of 2027. Primary path: 100k/month savings rate + IIS-A × 2 accounts (104k/year tax refund) + LQDT money market fund at ~17% APY. Tool quantifies and tracks progress toward this goal.

## Artifacts

- `web/main.py` — FastAPI: /savings, /iis, /ofz, /allocator, /rates, /screener, /benchmark, /backtest/{ticker}
- `src/collectors/smartlab_financials.py` — smart-lab IFRS scraper (revenue, EBITDA, net profit)
- `src/collectors/ofz.py` — MOEX ISS OFZ yields (TQOB board)
- `src/collectors/market_rates.py` — CBR rates, Yahoo Finance, CoinGecko
- `src/backtest/divbounce.py` — dividend bounce strategy backtester
- `moex.db` — SQLite: reports, div_events, ir_snapshots, price_history (gitignored)
