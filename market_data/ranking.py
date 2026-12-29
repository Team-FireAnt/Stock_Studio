"""거래대금, 거래량, 등락률 순위를 HTTP로 준다. 데이터베이스는 읽기만 한다.

하루의 체결을 모두 읽어야 해서, 여러 사람이 물어도 REFRESH_SECONDS에 한 번만 읽고 그 결과를 함께 쓴다.
주고받는 말의 모양은 market-data.md의 "순위"에 있다.
"""

import asyncio
import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from candles import FIRST_REALTIME_DAY, PREV_CLOSES, query
from history import LAST_DAY_QUERY, read_safely

REFRESH_SECONDS = 10
MAX_COUNT = 3000  # 모든 종목보다 많다. 화면이 가격이나 등락률로 거르려면 모두 받아야 한다
PREV_CLOSE_DAYS = 14

Sort = Literal["traded_value", "volume", "up", "down"]
Market = Literal["KOSPI", "KOSDAQ"]

# 가격, 거래량, 거래대금을 세는 방법은 history.py의 STOCK_QUERY와 같다. 그래서 종목 화면과 값이 같다.
MARKET_QUERY = """
WITH
    toDateTime({day:String} || ' 00:00:00', 'Asia/Seoul') AS day_start,
    trades AS (
        SELECT
            symbol,
            argMax(price, cum_volume) AS last_price,
            max(cum_volume) AS total_volume,
            toInt64(intDiv(toInt128(sum(toUInt64(price) * volume)) * max(cum_volume), sum(volume))) AS total_value,
            max(ts) AS last_ts
        FROM ticks_trade
        WHERE ts >= day_start AND ts < day_start + INTERVAL 1 DAY AND cum_volume > 0
        GROUP BY symbol
    )
SELECT
    s.code AS code, s.name AS name, s.market AS market,
    t.last_price AS price, t.total_volume AS volume, t.total_value AS traded_value,
    formatDateTime(t.last_ts, '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS time
FROM trades AS t
INNER JOIN (SELECT code, name, market FROM stocks FINAL) AS s ON s.code = t.symbol
SETTINGS output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""

# 하루의 KRX 정규장 종가. candles.py의 PREV_CLOSES가 고르는 종가와 같다.
REGULAR_CLOSE_QUERY = """
WITH toDateTime({day:String} || ' 00:00:00', 'Asia/Seoul') AS day_start
SELECT symbol AS code, argMax(price, cum_volume) AS close
FROM ticks_trade
WHERE ts >= day_start + INTERVAL 540 MINUTE AND ts < day_start + INTERVAL 940 MINUTE
  AND venue = 'KRX' AND cum_volume > 0
GROUP BY symbol
FORMAT JSONEachRow
"""

# 바로 앞 거래일에 거래가 없던 종목만 이것으로 찾는다. 14일 치를 읽어서 모든 종목을 이렇게 찾으면 오래 걸린다.
OLDER_CLOSE_QUERY = """
WITH
    toDateTime({day:String} || ' 00:00:00', 'Asia/Seoul') AS day_start,
""" + PREV_CLOSES + """
SELECT symbol AS code, last_close AS close FROM prev_closes
UNION ALL
SELECT symbol AS code, last_close AS close FROM prev_closes_from_change
SETTINGS output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""


class PrevCloses:
    """전일 종가. 하루 동안 바뀌지 않으므로 날이 바뀔 때만 읽는다."""

    def __init__(self) -> None:
        self._day: date | None = None
        self._closes: dict[str, int | None] = {}

    def find(self, day: date, codes: list[str]) -> dict[str, int | None]:
        """day 앞의 마지막 정규장 종가. 찾지 못한 종목은 None이다."""
        if day != self._day:
            self._closes = dict(_read_last_closes(day))
            self._day = day
        if missing := [code for code in codes if code not in self._closes]:
            rows = query(OLDER_CLOSE_QUERY, missing, param_day=day.isoformat(), param_first_realtime_day=FIRST_REALTIME_DAY)
            self._closes |= dict.fromkeys(missing) | {row["code"]: row["close"] for row in rows}
        return self._closes


def _read_last_closes(day: date) -> dict[str, int]:
    """바로 앞 거래일의 종가. 주말과 공휴일에는 체결이 없으므로 체결이 있는 날까지 거슬러 간다."""
    for ago in range(1, PREV_CLOSE_DAYS + 1):
        earlier = day - timedelta(days=ago)
        if earlier < date.fromisoformat(FIRST_REALTIME_DAY):
            break
        if closes := {row["code"]: row["close"] for row in query(REGULAR_CLOSE_QUERY, [], param_day=earlier.isoformat())}:
            return closes
    return {}


class MarketSnapshot:
    """가장 최근 거래일에 거래된 모든 종목. 한꺼번에 여럿이 물어도 한 번만 읽는다."""

    def __init__(self) -> None:
        self._prev_closes = PrevCloses()
        self._lock = asyncio.Lock()
        self._stocks: list[dict] = []
        self._read_at: float | None = None

    async def read(self) -> list[dict]:
        async with self._lock:
            if self._read_at is None or time.monotonic() - self._read_at >= REFRESH_SECONDS:
                self._stocks = await read_safely(self._read_stocks)
                self._read_at = time.monotonic()
            return self._stocks

    def _read_stocks(self) -> list[dict]:
        day = next(iter(query(LAST_DAY_QUERY, [])))["day"]
        stocks = list(query(MARKET_QUERY, [], param_day=day))
        closes = self._prev_closes.find(date.fromisoformat(day), [stock["code"] for stock in stocks])
        return [_add_change(stock, closes[stock["code"]]) for stock in stocks]


def _add_change(stock: dict, prev_close: int | None) -> dict:
    change_pct = round((stock["price"] / prev_close - 1) * 100, 2) if prev_close else None
    return stock | {"prev_close": prev_close, "change_pct": change_pct}


ORDERS: dict[str, Callable[[dict], float]] = {
    "traded_value": lambda stock: -stock["traded_value"],
    "volume": lambda stock: -stock["volume"],
    "up": lambda stock: -stock["change_pct"],
    "down": lambda stock: stock["change_pct"],
}


def rank(stocks: list[dict], sort: Sort, market: Market | None, count: int) -> dict:
    """up은 오른 종목만, down은 내린 종목만 준다. 값이 같으면 거래대금이 많은 종목이 먼저다."""
    chosen = [stock for stock in stocks if market in (None, stock["market"])]
    if sort in ("up", "down"):
        sign = 1 if sort == "up" else -1
        chosen = [stock for stock in chosen if (stock["change_pct"] or 0) * sign > 0]
    order = ORDERS[sort]
    chosen.sort(key=lambda stock: (order(stock), -stock["traded_value"], stock["code"]))
    return {
        "time": max((stock["time"] for stock in stocks), default=None),
        "rows": [{"rank": place} | stock for place, stock in enumerate(chosen[:count], 1)],
    }


router = APIRouter()
snapshot = MarketSnapshot()


@router.get("/ranking")
async def get_ranking(sort: Sort = "traded_value", market: Market | None = None,
                      count: Annotated[int, Query(ge=1, le=MAX_COUNT)] = 50) -> dict:
    return rank(await snapshot.read(), sort, market, count)
