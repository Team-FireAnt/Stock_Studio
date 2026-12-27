"""거래 현황: 한 종목의 하루 체결을 시간과 가격대로 나눠 센다."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

import numpy as np

from . import rules
from .quotes import in_order, pct, regular_only, ticks

BIG_TRADES = 20


def day_flow(day: date, trades: np.ndarray, base: int | None, daily: list[dict[str, Any]]) -> dict[str, Any]:
    """types.ts 의 Flow. trades 는 그날의 모든 체결, base 는 전일 종가다.

    체결강도, 매수·매도, 가격대별 거래는 화면의 다른 시세처럼 정규장 체결로만 센다.
    """
    rows = in_order(regular_only(trades, day))
    buy, sell = (np.where(rows["side"] == side, rows["volume"], 0).astype("i8") for side in (1, 2))
    by_value = np.argsort(-_value(trades), kind="stable")[:BIG_TRADES]
    return {
        "day": day.isoformat(),
        "strength": _strength(rows["ts"], np.cumsum(buy), np.cumsum(sell)),
        "sides": {"buy": int(buy.sum()), "sell": int(sell.sum())},
        "by_price": _by_price(rows["price"], buy, sell),
        "big": ticks(trades[by_value], lambda _: base),
        "daily": daily,
    }


def _value(trades: np.ndarray) -> np.ndarray:
    return trades["price"].astype("i8") * trades["volume"]


def _strength(ts: np.ndarray, buy: np.ndarray, sell: np.ndarray) -> list[list[float]]:
    """분마다 그때까지의 체결강도. buy 와 sell 은 누적이다. 매도 체결이 아직 없으면 나눌 수 없어 뺀다."""
    minute = ts // 60 * 60
    last = np.flatnonzero(np.append(minute[1:] != minute[:-1], len(ts) > 0))  # 분마다 마지막 체결
    return [[int(minute[i]), round(float(buy[i] / sell[i]) * 100, 2)] for i in last if sell[i]]


def _by_price(price: np.ndarray, buy: np.ndarray, sell: np.ndarray) -> list[dict[str, int]]:
    """가격마다 매수와 매도 체결 수량. 비싼 가격부터."""
    prices, where = np.unique(price, return_inverse=True)
    bought, sold = np.zeros(len(prices), "i8"), np.zeros(len(prices), "i8")
    np.add.at(bought, where, buy)
    np.add.at(sold, where, sell)
    return [{"price": int(p), "buy": int(b), "sell": int(s)} for p, b, s in zip(prices, bought, sold)][::-1]


def daily_rows(days: Sequence[date], bars: Sequence[np.ndarray],
               base_of: Callable[[date], int | None]) -> list[dict[str, Any]]:
    """날마다의 1분봉을 하루 한 줄로. 최신부터다. base_of 는 앞 거래일 기록이 없는 날의 전일 종가를 준다."""
    out: list[dict[str, Any]] = []
    before: tuple[date, int] | None = None
    for day, b in zip(days, bars):
        if not len(b):
            continue
        close = int(b["close"][-1])
        base = before[1] if before and before[0] == rules.prev_trading_day(day) else base_of(day)
        out.append({
            "day": day.isoformat(), "open": int(b["open"][0]), "high": int(b["high"].max()), "low": int(b["low"].min()),
            "close": close, "change_pct": pct(close, base),
            "volume": int(b["volume"].sum()), "value": int(b["value"].sum()),
        })
        before = day, close
    return out[::-1]
