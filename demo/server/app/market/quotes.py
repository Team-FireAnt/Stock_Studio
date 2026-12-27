"""한 순간의 시세를 만든다.

- 지금: `Board`가 하루치 배열(DayMatrix)에서 전 종목을 한꺼번에 계산한다. 만든 뒤에는 바꾸지 않아 어느 스레드에서나 그냥 읽는다.
- 과거의 한 순간: `quote_of`와 `prices_at`이 그때까지 도착한 체결만으로 다시 계산한다.

두 길 모두 `make_quote`로 끝나므로 같은 체결이면 같은 값이 나온다.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import date
from typing import Any

import numpy as np

from . import rules
from .matrix import MARKETS, MINUTES, DayMatrix, index_change
from .store import Store, sym
from .universe import Stock

SURGE_MINUTES = 5
MARKET_NAMES = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}
NO_INDEX_NOTE = "지금 읽는 시세에는 지수가 없어요."
INDEX_NOTE = "모으고 있는 보통주의 등락률을 시가총액으로 가중 평균한 값이에요. 거래소의 공식 지수가 아니에요."
SIDES = ("unknown", "buy", "sell")
PCT_DIGITS = 6  # 화면에서 둘째 자리로 한 번 더 반올림한다. 넷째 자리까지만 보내면 0.08496% 가 0.085% 를 거쳐 0.09% 로 보인다
CLOCK_SLACK_S = 60  # 거래소 시계가 우리보다 조금 빨라도 놓치지 않게 지금보다 이만큼 뒤까지 찾는다


def pct(price: float | None, base: float | None) -> float | None:
    """base 에서 price 까지의 변화(%). 3% 는 3.0."""
    return round((price / base - 1) * 100, PCT_DIGITS) if price is not None and base else None


def limits_of(stock: Stock, day: date | None, prev: int | None, low: int | None,
              high: int | None) -> tuple[int, int] | tuple[None, None]:
    """그날의 (하한가, 상한가). 모르면 둘 다 None."""
    return rules.limits_of_day(prev, low, high, listing_day=day is not None and stock.listed == day) or (None, None)


def make_quote(stock: Stock, day: date | None, prev: int | None, *, price: int | None = None, open: int | None = None,
               high: int | None = None, low: int | None = None, volume: int = 0, value: int = 0, buy: int = 0,
               sell: int = 0, t: int | None = None) -> dict[str, Any]:
    """types.ts 의 Quote. 아직 체결이 없으면(price 없음) 전일 종가를 보여 주고 등락률은 비워 둔다."""
    shown = price if price is not None else prev
    lower, upper = limits_of(stock, day, prev, low, high)
    return {
        "symbol": stock.symbol, "name": stock.name, "market": stock.market,
        "price": shown, "prev_close": prev,
        "change": price - prev if price is not None and prev else None, "change_pct": pct(price, prev),
        "open": open, "high": high, "low": low, "volume": volume, "value": value,
        "strength": round(buy / sell * 100, 2) if sell else None,
        "market_cap": shown * stock.shares if shown and stock.shares else stock.market_cap,
        "t": t, "limit": None if price is None else "upper" if price == upper else "lower" if price == lower else None,
        "upper_limit": upper, "lower_limit": lower,
    }


class Board:
    """지금 보여 줄 전 종목의 시세와 지수. 배열의 줄 순서는 모두 symbols 와 같고, 모르는 값은 nan 이다."""

    def __init__(self, matrix: DayMatrix, store: Store):
        self.day, self.open_at = matrix.day, matrix.open_at
        self._universe = store.universe
        self._prev_closes = store.prev_closes(matrix.day)
        self.symbols = np.array(matrix.symbols, dtype="U6")
        self.index = dict(matrix.index)
        stocks = [self._universe.get(s) for s in matrix.symbols]
        self.market = np.array([s.market if s else "" for s in stocks], dtype="U6")  # 종목 마스터에 없는 종목은 빈칸

        rows = np.arange(len(stocks))
        seen = ~np.isnan(matrix.close)
        self.last = np.where(seen.any(axis=1), MINUTES - 1 - seen[:, ::-1].argmax(axis=1), -1)  # 종목마다 마지막 체결이 있던 분
        self.minute = int(self.last.max(initial=-1))  # 시장 전체에서 마지막 체결이 있던 분
        self.prev = matrix.prev
        self.price = matrix.close[rows, self.last].astype("f8")
        self.open = matrix.open[rows, seen.argmax(axis=1)].astype("f8")
        self.high, self.low = np.fmax.reduce(matrix.high, axis=1), np.fmin.reduce(matrix.low, axis=1)
        self.volume, self.value = matrix.volume.sum(axis=1), matrix.value.sum(axis=1)
        self.buy, self.sell = matrix.buy.sum(axis=1), matrix.sell.sum(axis=1)
        self.change_pct = np.round((self.price / self.prev - 1) * 100, PCT_DIGITS)
        self.moves = {s: c for s, c in zip(matrix.symbols, self.change_pct.tolist()) if c == c}  # nan 은 자기와 같지 않다

        before = matrix.last_close(self.minute - SURGE_MINUTES)
        before = np.where(np.isnan(before), self.open, before)  # 그때 아직 체결이 없었으면 오늘 시가부터 본다
        self.surge_pct = np.round((self.price / before - 1) * 100, PCT_DIGITS)

        # 끝난 분까지의 거래량. 아직 진행 중인 분을 지난 날의 꽉 찬 분과 견주면 언제나 적게 나온다. 봉만 있으면 모두 끝난 분이다
        self.done = self.minute if self.minute == MINUTES - 1 or not store.has.trades else self.minute - 1
        self.done_volume = matrix.volume[:, : self.done + 1].sum(axis=1)
        self.indices = self._indices(matrix, store)

    @property
    def at(self) -> int | None:
        """마지막 체결이 있던 분의 시각."""
        return self.open_at + self.minute * 60 if self.minute >= 0 else None

    def quote(self, symbol: str) -> dict[str, Any] | None:
        """종목 하나의 Quote. 체결 시각 t 는 분 단위다. 종목 마스터에 없는 종목이면 None."""
        stock = self._universe.get(symbol)
        if not stock:
            return None
        i = self.index.get(symbol, -1)
        if i < 0 or self.last[i] < 0:
            return make_quote(stock, self.day, self._prev_closes.get(symbol))
        prev = self.prev[i]
        return make_quote(
            stock, self.day, None if np.isnan(prev) else int(prev), price=int(self.price[i]), open=int(self.open[i]),
            high=int(self.high[i]), low=int(self.low[i]), volume=int(self.volume[i]), value=int(self.value[i]),
            buy=int(self.buy[i]), sell=int(self.sell[i]), t=self.open_at + int(self.last[i]) * 60)

    def value_rank(self, symbol: str) -> int | None:
        """거래대금이 몇 번째로 큰지."""
        i = self.index.get(symbol, -1)
        return int((self.value > self.value[i]).sum()) + 1 if i >= 0 and self.last[i] >= 0 else None

    def busiest(self, n: int) -> list[str]:
        """거래대금이 가장 큰 종목들."""
        return self.symbols[np.argsort(-self.value, kind="stable")[:n]].tolist()

    def _indices(self, matrix: DayMatrix, store: Store) -> dict[str, Any]:
        """types.ts 의 Indices. 종목이 몇 개뿐이면 시장이 얼마나 움직였는지 알 수 없어서 items 를 비운다."""
        if not store.has.index:
            return {"day": self.day.isoformat(), "at": self.at, "items": [], "note": NO_INDEX_NOTE}
        lines = index_change(store, matrix.day, matrix.symbols, matrix.close[:, : self.minute + 1], matrix.prev)
        cards = []
        for market in MARKETS:
            mine = self.market == market
            change = self.change_pct[mine]
            values = lines[market].tolist() if mine.any() else []
            line = [[self.open_at + i * 60, round(v * 100, 4)] for i, v in enumerate(values)]  # 전략이 보는 값과 같은 자리까지
            cards.append({
                "market": market, "name": MARKET_NAMES[market], "change_pct": line[-1][1] if line else None,
                "up": int((change > 0).sum()), "flat": int((change == 0).sum()), "down": int((change < 0).sum()),
                "value": int(self.value[mine].sum()), "line": line,
            })
        return {"day": self.day.isoformat(), "at": self.at, "items": cards, "note": INDEX_NOTE}


# ---- 과거의 한 순간 -------------------------------------------------------------


def in_order(trades: np.ndarray) -> np.ndarray:
    """체결된 순서로. 거래소 시각이 초 단위라 같은 초 안에서는 누적 거래량, 그다음 수신 시각으로 본다."""
    return trades[np.lexsort((trades["recv"], trades["cum"], trades["ts"]))]


def regular_only(trades: np.ndarray, day: date) -> np.ndarray:
    """그날의 체결에서 정규장 것만. store 가 DB 에서 고르는 기준과 같다."""
    ends = np.array([rules.at(day, t) for t in (rules.REGULAR_DATA_END, rules.CLOSING_AUCTION)])  # KRX, NXT
    return trades[(trades["ts"] >= rules.at(day, rules.REGULAR_OPEN)) & (trades["ts"] < ends[trades["nxt"]])]


def session_trades(store: Store, symbol: str, day: date, at: int) -> np.ndarray:
    """그날 정규장의 체결 가운데 at 까지 도착한 것."""
    end = min(at + CLOCK_SLACK_S, rules.at(day, rules.REGULAR_DATA_END))
    return store.trades([symbol], rules.at(day, rules.REGULAR_OPEN), end, recv_until=at * 1_000_000, regular=True)


def bars_at(store: Store, symbols: Iterable[str], day: date, at: int) -> np.ndarray:
    """그날 정규장의 1분봉 가운데 at 까지 끝난 것. 체결이 없는 저장소에서 쓴다."""
    end = min(at - 59, rules.at(day, rules.REGULAR_DATA_END))
    return store.minute_bars(list(symbols), rules.at(day, rules.REGULAR_OPEN), end)


def quote_at(store: Store, stock: Stock, day: date, at: int) -> dict[str, Any]:
    """그날 at 까지 도착한 시세로 만든 Quote."""
    prev = store.prev_closes(day).get(stock.symbol)
    if store.has.trades:
        return quote_of(stock, day, prev, session_trades(store, stock.symbol, day, at))
    bars = bars_at(store, [stock.symbol], day, at)
    if not len(bars):
        return make_quote(stock, day, prev)
    return make_quote(
        stock, day, prev, price=int(bars["close"][-1]), open=int(bars["open"][0]), high=int(bars["high"].max()),
        low=int(bars["low"].min()), volume=int(bars["volume"].sum()), value=int(bars["value"].sum()), t=int(bars["t"][-1]))


def quote_of(stock: Stock, day: date, prev: int | None, trades: np.ndarray) -> dict[str, Any]:
    """한 종목의 정규장 체결로 만든 Quote."""
    if not len(trades):
        return make_quote(stock, day, prev)
    rows = in_order(trades)
    price, volume = rows["price"].astype("i8"), rows["volume"].astype("i8")
    return make_quote(
        stock, day, prev, price=int(price[-1]), open=int(price[0]), high=int(price.max()), low=int(price.min()),
        volume=int(volume.sum()), value=int((price * volume).sum()), buy=int(volume[rows["side"] == 1].sum()),
        sell=int(volume[rows["side"] == 2].sum()), t=int(rows["ts"][-1]))


def prices_at(store: Store, symbols: Iterable[str], day: date, at: int) -> dict[str, int]:
    """종목마다 at 까지 도착한 마지막 정규장 체결가. 그때까지 체결이 없었으면 빠져 있다.

    자주 거래되는 종목은 최근 3분만 읽으면 되고, 거기 없는 종목은 체결이 드물어서 하루를 다 읽어도 가볍다.
    """
    if not store.has.trades:
        return {sym(b["symbol"]): int(b["close"]) for b in bars_at(store, symbols, day, at)}  # 종목마다 마지막 봉이 남는다
    opened = rules.at(day, rules.REGULAR_OPEN)
    end = min(at + CLOCK_SLACK_S, rules.at(day, rules.REGULAR_DATA_END))
    found: dict[str, int] = {}
    for start in (end - CLOCK_SLACK_S - 180, opened):
        missing = [s for s in symbols if s not in found]
        rows = in_order(store.trades(missing, max(start, opened), end, recv_until=at * 1_000_000, regular=True))
        found |= {sym(s): int(p) for s, p in zip(rows["symbol"], rows["price"])}  # 뒤에 온 것이 남으므로 마지막 체결가다
    return found


# ---- 체결과 호가 한 건 -------------------------------------------------------------


def ticks(trades: np.ndarray, base_of: Callable[[date], int | None]) -> list[dict[str, Any]]:
    """types.ts 의 TradeTick 목록. base_of 는 그 체결이 있던 날의 기준 가격(전일 종가)을 준다."""
    bases: dict[date, int | None] = {}
    out = []
    for r in trades:
        t, price = int(r["ts"]), int(r["price"])
        day = rules.day_of(t)
        if day not in bases:
            bases[day] = base_of(day)
        out.append({"t": t, "price": price, "volume": int(r["volume"]), "side": SIDES[r["side"]],
                    "change_pct": pct(price, bases[day])})
    return out


def shown_books(store: Store, books: Iterable[dict[str, Any]], until: int, *, recv_until: int | None = None) -> list[dict[str, Any]]:
    """types.ts 의 Book 목록. 수신 시각과 거래소는 서버 안에서만 쓴다.

    정규장이 아닐 때의 호가에는 until(초)까지 마지막으로 체결된 가격을 붙인다. 화면의 현재가는 정규장의 것이라 그 호가와 맞지 않기
    때문이다. 장 시작 전의 시세는 아직 앞 거래일의 것이라, 그날의 전일 종가와 상한가, 하한가도 붙인다.
    """
    out = [{k: v for k, v in b.items() if k not in ("recv", "venue")}
           | {"session": rules.part_of_day(b["t"]), "price": None, "base": None} for b in books]
    off = [b for b in out if b["session"] != "regular"]
    if off:
        opened = rules.at(rules.day_of(max(b["t"] for b in off)), rules.NXT_OPEN)
        last = store.last_prices((b["symbol"] for b in off), opened, until, recv_until=recv_until)
        for b in off:
            b["price"] = last.get(b["symbol"])
            if b["session"] == "pre":
                b["base"] = _base(store, b["symbol"], rules.day_of(b["t"]))
    return out


def _base(store: Store, symbol: str, day: date) -> dict[str, int | None]:
    """types.ts 의 Book.base. 아직 정규장이 열리지 않은 날의 전일 종가와 가격제한폭."""
    stock, prev = store.universe.get(symbol), store.prev_closes(day).get(symbol)
    lower, upper = limits_of(stock, day, prev, None, None) if stock else (None, None)
    return {"prev_close": prev, "upper_limit": upper, "lower_limit": lower}
