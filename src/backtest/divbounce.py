"""
Idea 4: Dividend bounce backtester.
Strategy: buy T-30 before ex-div date, sell at T+N.
Metrics: avg_return, win_rate, max_drawdown.
"""
from __future__ import annotations

import bisect
from datetime import date, timedelta
from typing import NamedTuple


class Trade(NamedTuple):
    ticker: str
    buy_date: str
    sell_date: str
    buy_price: float
    sell_price: float
    return_pct: float
    ex_div_date: str
    dividend: float


class BacktestResult(NamedTuple):
    ticker: str
    trades: list[Trade]
    avg_return_pct: float
    win_rate: float
    max_drawdown_pct: float
    n_trades: int


def _find_price(prices: list[tuple[str, float]], target_date: str) -> float | None:
    """Find close price on or after target_date. prices sorted by date asc."""
    if not prices or target_date < prices[0][0]:
        return None
    dates = [p[0] for p in prices]
    idx = bisect.bisect_left(dates, target_date)
    if idx < len(prices):
        return prices[idx][1]
    return None


def run_divbounce(
    ticker: str,
    div_events: list[dict],
    price_history: list[tuple[str, float]],
    buy_offset: int = -30,
    sell_offset: int = 5,
) -> BacktestResult:
    """
    div_events: [{board_date: str, amount: float}, ...]
    price_history: [(trade_date_str, close_price), ...] sorted asc
    buy_offset: days before ex-div date to buy (negative = before)
    sell_offset: days after ex-div to sell
    """
    trades: list[Trade] = []

    for event in div_events:
        ex_div_str = event.get("board_date")
        dividend = event.get("board_amount") or event.get("amount", 0)
        if not ex_div_str or not dividend:
            continue

        try:
            ex_div = date.fromisoformat(ex_div_str)
        except ValueError:
            continue

        buy_target = (ex_div + timedelta(days=buy_offset)).isoformat()
        sell_target = (ex_div + timedelta(days=sell_offset)).isoformat()

        buy_price = _find_price(price_history, buy_target)
        sell_price = _find_price(price_history, sell_target)

        if buy_price is None or sell_price is None or buy_price == 0:
            continue

        ret_pct = (sell_price - buy_price) / buy_price * 100
        trades.append(Trade(
            ticker=ticker,
            buy_date=buy_target,
            sell_date=sell_target,
            buy_price=buy_price,
            sell_price=sell_price,
            return_pct=ret_pct,
            ex_div_date=ex_div_str,
            dividend=float(dividend),
        ))

    if not trades:
        return BacktestResult(ticker, [], 0.0, 0.0, 0.0, 0)

    returns = [t.return_pct for t in trades]
    avg_return = sum(returns) / len(returns)
    win_rate = sum(1 for r in returns if r > 0) / len(returns)
    max_drawdown = _compute_max_drawdown(returns)

    return BacktestResult(
        ticker=ticker,
        trades=trades,
        avg_return_pct=round(avg_return, 2),
        win_rate=round(win_rate, 3),
        max_drawdown_pct=round(max_drawdown, 2),
        n_trades=len(trades),
    )


def _compute_max_drawdown(returns: list[float]) -> float:
    peak = 0.0
    max_dd = 0.0
    cumulative = 0.0
    for r in returns:
        cumulative += r
        if cumulative > peak:
            peak = cumulative
        dd = peak - cumulative
        if dd > max_dd:
            max_dd = dd
    return max_dd


def format_backtest_result(result: BacktestResult) -> str:
    if result.n_trades == 0:
        return f"{result.ticker}: недостаточно данных"
    return (
        f"**{result.ticker}** ({result.n_trades} сделок): "
        f"avg={result.avg_return_pct:+.2f}% | "
        f"win={result.win_rate:.0%} | "
        f"max_dd={result.max_drawdown_pct:.2f}%"
    )
