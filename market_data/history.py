"""지난 봉, 종목 정보, 그때의 호가를 HTTP로 준다. 데이터베이스는 읽기만 한다.

지난 봉은 날짜에 따라 가져오는 곳이 다르다.
- 2026-12-24까지의 1분봉과 일봉: LS증권에서 받아 둔 봉(ls_candles_minute, ls_candles_daily)을 쓴다. 체결로 만드는 것보다 훨씬 빠르다.
- 그 뒤: 체결로 만든다. 장중 봉과 똑같다.
주고받는 말의 모양은 market-data.md의 "지난 봉, 종목 정보, 그때의 호가"에 있다.
"""

import asyncio
import logging
from collections.abc import Callable, Iterable
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import AfterValidator, BeforeValidator

from candles import FIRST_REALTIME_DAY, PREV_CLOSES, query, read_candles
from messages import MAX_CODES, Code
from orderbook import read_orderbooks

logger = logging.getLogger("uvicorn.error")

SEOUL = timezone(timedelta(hours=9))
FIRST_TICK_DAY = date(2026, 12, 28)  # 받아 둔 1분봉이 끝난 뒤 첫 거래일
MINUTES = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60}
MAX_COUNT = 1000

# LS는 봉이 끝난 시각을 적으므로 1분을 빼서 시작한 시각으로 바꾼다. 15:30에 적힌 봉만은 15:30 종가 거래라서 그대로 둔다.
# 거래대금은 LS가 백만 원 단위로 줄 때가 있어, 가격 x 거래량보다 훨씬 작으면 원으로 바꾼다.
LS_MINUTE_QUERY = """
WITH
    minutes AS (
        SELECT
            if(formatDateTime(ts, '%H:%i', 'Asia/Seoul') = '15:30', ts, ts - INTERVAL 1 MINUTE) AS opened,
            toDate(ts, 'Asia/Seoul') AS day,
            open, high, low, close, volume,
            if(value * 2 < close * volume, value * 1000000, value) AS won
        FROM ls_candles_minute FINAL
        WHERE symbol IN {codes:Array(String)} AND ts < toDateTime({first_tick_day:String} || ' 00:00:00', 'Asia/Seoul')
          AND volume > 0
    ),
    prev_closes AS (
        SELECT day, lagInFrame(toNullable(regular_close)) OVER (
            ORDER BY day ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS prev_close
        FROM (
            SELECT day, argMax(close, opened) AS regular_close
            FROM minutes
            WHERE formatDateTime(opened, '%H:%i', 'Asia/Seoul') BETWEEN '09:00' AND '15:30'
            GROUP BY day
        )
    )
SELECT
    {codes:Array(String)}[1] AS code,
    formatDateTime(bar_open, '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS time,
    formatDateTime(bar_open + toIntervalMinute({minutes:UInt32}), '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS bar_close_time,
    multiIf(
        formatDateTime(bar_open, '%H:%i', 'Asia/Seoul') < '09:00', 'pre',
        formatDateTime(bar_open, '%H:%i', 'Asia/Seoul') < '15:40', 'regular',
        'after'
    ) AS session,
    b.open AS open, b.high AS high, b.low AS low, b.close AS close, b.volume AS volume, b.won AS traded_value,
    p.prev_close AS prev_close
FROM (
    SELECT
        day,
        toStartOfInterval(opened, toIntervalMinute({minutes:UInt32}), 'Asia/Seoul') AS bar_open,
        argMin(minutes.open, opened) AS open,
        max(minutes.high) AS high,
        min(minutes.low) AS low,
        argMax(minutes.close, opened) AS close,
        sum(minutes.volume) AS volume,
        sum(minutes.won) AS won
    FROM minutes
    GROUP BY day, bar_open
    HAVING bar_open < toDateTime({before:Int64})
    ORDER BY bar_open DESC
    LIMIT {count:UInt32}
) AS b
LEFT JOIN prev_closes AS p ON p.day = b.day
ORDER BY bar_open
SETTINGS join_use_nulls = 1, output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""

# 가격이 0 이하인 봉은 LS가 준 값이 넘친 것이라 뺀다. 전일 종가는 바로 앞 일봉의 종가다(같은 기준으로 고쳐진 가격이라 견줄 수 있다).
LS_DAILY_QUERY = """
SELECT
    symbol AS code, toString(day) AS day, open, high, low, close, volume,
    if(value * 2 < close * volume, value * 1000000, value) AS traded_value
FROM ls_candles_daily FINAL
WHERE symbol IN {codes:Array(String)} AND volume > 0 AND least(open, high, low, close) > 0
ORDER BY day
SETTINGS output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""

SEARCH_QUERY = """
SELECT code
FROM stocks FINAL
WHERE positionCaseInsensitiveUTF8(name, {text:String}) > 0 OR startsWith(code, upper({text:String}))
ORDER BY lowerUTF8(name) != lowerUTF8({text:String}), positionCaseInsensitiveUTF8(name, {text:String}) != 1, lengthUTF8(name), name
LIMIT {count:UInt32}
FORMAT JSONEachRow
"""

# 삼성전자는 장이 열리면 늘 거래되므로, 다른 종목에 아직 체결이 없어도 가장 최근 거래일을 알 수 있다.
LAST_DAY_QUERY = """
SELECT toString(toDate(max(ts), 'Asia/Seoul')) AS day
FROM ticks_trade
WHERE symbol = '005930' AND ts >= now() - INTERVAL 14 DAY
FORMAT JSONEachRow
"""

# 거래량은 누적 거래량(cum_volume)을 쓴다. 못 받은 체결이 있으면 거래대금은 받은 체결의 평균 가격으로 계산한다.
STOCK_QUERY = """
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
        WHERE symbol IN {codes:Array(String)} AND ts >= day_start AND ts < day_start + INTERVAL 1 DAY AND cum_volume > 0
        GROUP BY symbol
    ),
""" + PREV_CLOSES + """
SELECT
    s.code AS code, s.name AS name, s.market AS market,
    t.last_price AS price,
    coalesce(p.last_close, c.last_close) AS prev_close,
    round((t.last_price / prev_close - 1) * 100, 2) AS change_pct,
    ifNull(t.total_volume, 0) AS volume,
    ifNull(t.total_value, 0) AS traded_value,
    formatDateTime(t.last_ts, '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS time
FROM (SELECT code, name, market FROM stocks FINAL WHERE code IN {codes:Array(String)}) AS s
LEFT JOIN trades AS t ON t.symbol = s.code
LEFT JOIN prev_closes AS p ON p.symbol = s.code
LEFT JOIN prev_closes_from_change AS c ON c.symbol = s.code
ORDER BY indexOf({codes:Array(String)}, code)
SETTINGS join_use_nulls = 1, output_format_json_quote_64bit_integers = 0
FORMAT JSONEachRow
"""


# 지수는 약 10초에 한 번 들어온다. 장이 끝난 뒤나 쉬는 날에는 마지막 거래일의 값을 준다.
INDEX_QUERY = """
SELECT
    transform(code, ['001', '301'], ['KOSPI', 'KOSDAQ'], '') AS name,
    argMax(price, (market_index.ts, recv_ts)) AS value,
    round(argMax(change_rate, (market_index.ts, recv_ts)), 2) AS change_pct,
    formatDateTime(max(market_index.ts), '%Y-%m-%dT%H:%i:%S+09:00', 'Asia/Seoul') AS time
FROM market_index
WHERE code IN ('001', '301') AND market_index.ts >= now() - INTERVAL 14 DAY
GROUP BY code
ORDER BY code
FORMAT JSONEachRow
"""


@lru_cache(maxsize=64)
def _read_finished_day(day: date, minutes: int, code: str) -> tuple[dict, ...]:
    return tuple(read_candles(day, minutes, [code]))


def _read_day(day: date, minutes: int, code: str) -> Iterable[dict]:
    """지난 날의 봉은 바뀌지 않으므로 기억해 두고, 오늘의 봉은 늘 다시 읽는다."""
    if day < datetime.now(SEOUL).date():
        return _read_finished_day(day, minutes, code)
    return read_candles(day, minutes, [code])


def _trading_days(first: date, last: date) -> Iterable[date]:
    """늦은 날부터 준다. 공휴일은 모르므로 그대로 들어 있고, 읽으면 봉이 없다."""
    days = (last - timedelta(days=ago) for ago in range((last - first).days + 1))
    return (day for day in days if day.weekday() < 5)


def _read_minute_candles(code: str, minutes: int, before: datetime, count: int) -> list[dict]:
    candles: list[dict] = []
    for day in _trading_days(FIRST_TICK_DAY, min(before, datetime.now(SEOUL)).date()):
        if len(candles) >= count:
            break
        candles = [candle for candle in _read_day(day, minutes, code) if candle["time"] < before.isoformat()] + candles
    if len(candles) < count:
        older = query(LS_MINUTE_QUERY, [code], param_first_tick_day=FIRST_TICK_DAY.isoformat(), param_minutes=minutes,
                      param_before=int(before.timestamp()), param_count=count - len(candles))
        candles = [*older, *candles]
    return candles[-count:]


def _read_daily_candles(code: str, before: datetime, count: int) -> list[dict]:
    """LS에서 받아 둔 일봉 뒤로는 1분봉을 하루씩 합쳐 잇는다. 오늘은 아직 끝나지 않은 봉이라 주지 않는다."""
    days = {date.fromisoformat(row.pop("day")): row for row in query(LS_DAILY_QUERY, [code])}
    first = max(max(days, default=date.min) + timedelta(days=1), FIRST_TICK_DAY)
    yesterday = datetime.now(SEOUL).date() - timedelta(days=1)
    for day in reversed(list(_trading_days(first, yesterday))):
        if minutes := _read_day(day, 1, code):
            days[day] = {
                "code": code, "open": minutes[0]["open"], "high": max(candle["high"] for candle in minutes),
                "low": min(candle["low"] for candle in minutes), "close": minutes[-1]["close"],
                "volume": sum(candle["volume"] for candle in minutes),
                "traded_value": sum(candle["traded_value"] for candle in minutes),
            }
    candles, prev_close = [], None
    for day, prices in days.items():
        opened = datetime.combine(day, time(), SEOUL)
        candles.append({"code": code, "time": opened.isoformat(), "bar_close_time": (opened + timedelta(days=1)).isoformat(),
                        "session": None} | prices | {"prev_close": prev_close})
        prev_close = prices["close"]
    return [candle for candle in candles if candle["time"] < before.isoformat()][-count:]


def read_past_candles(code: str, interval: str, before: datetime, count: int) -> dict:
    """before보다 먼저 시작한, 끝난 봉을 count개까지 오래된 것부터 준다."""
    if interval == "1d":
        candles = _read_daily_candles(code, before, count + 1)
    else:
        candles = _read_minute_candles(code, MINUTES[interval], before, count + 1)
    return {"candles": candles[-count:], "more": len(candles) > count}


def read_stocks(codes: list[str]) -> list[dict]:
    """가장 최근 거래일의 마지막 체결가, 거래량, 거래대금. 없는 종목은 빠진다."""
    day = next(iter(query(LAST_DAY_QUERY, [])))["day"]
    return list(query(STOCK_QUERY, codes, param_day=day, param_first_realtime_day=FIRST_REALTIME_DAY))


def read_indices() -> list[dict]:
    """코스피와 코스닥의 가장 최근 값. 값이 없으면 빠진다."""
    return list(query(INDEX_QUERY, []))


def search_stocks(text: str) -> list[dict]:
    """이름에 text가 들어 있거나 코드가 text로 시작하는 종목."""
    text = text.replace("\\", "").strip()
    codes = [row["code"] for row in query(SEARCH_QUERY, [], param_text=text, param_count=MAX_CODES)] if text else []
    return read_stocks(codes) if codes else []


def read_orderbook_at(code: str, at: datetime) -> dict | None:
    """at과 같거나 그보다 앞선, 그날의 호가 가운데 가장 늦은 것."""
    midnight = at.replace(hour=0, minute=0, second=0)
    book = next(iter(read_orderbooks(midnight, [code], until=at + timedelta(seconds=1))), None)
    return book and {key: value for key, value in book.items() if key != "code"}


def _restore_plus(text: object) -> object:
    """주소에 +09:00을 그대로 쓰면 +가 빈칸으로 바뀌어 온다."""
    return text.replace(" ", "+") if isinstance(text, str) else text


def _in_seoul(moment: datetime) -> datetime:
    """시간대를 빼고 적으면 한국 시각으로 본다."""
    return (moment if moment.tzinfo else moment.replace(tzinfo=SEOUL)).astimezone(SEOUL).replace(microsecond=0)


Moment = Annotated[datetime, BeforeValidator(_restore_plus), AfterValidator(_in_seoul)]
router = APIRouter()
reading = asyncio.Semaphore(2)  # 수집기와 같은 서버라서, 한꺼번에 많이 물어도 두 개씩만 읽는다


async def read_safely[Result](read: Callable[..., Result], *arguments: object) -> Result:
    async with reading:
        try:
            return await asyncio.to_thread(read, *arguments)
        except (RuntimeError, OSError) as error:  # 데이터베이스가 꺼졌거나 조회에 실패했다
            logger.exception("시세를 읽지 못했습니다: %s", arguments)
            raise HTTPException(502, "시세를 읽지 못했습니다. 서버 로그를 보세요.") from error


async def read_days(days: list[date], minutes: int, codes: list[str]) -> list[dict]:
    """여러 날의 분봉. 전략을 지난 며칠에 돌릴 때 쓴다."""
    candles: list[dict] = []
    for day in days:
        if day.weekday() < 5 and day <= datetime.now(SEOUL).date():
            for code in codes:
                candles += await read_safely(_read_day, day, minutes, code)
    return candles


@router.get("/candles")
async def get_candles(code: Code, interval: Literal["1m", "5m", "15m", "30m", "1h", "1d"] = "1m",
                      before: Moment | None = None, count: Annotated[int, Query(ge=1, le=MAX_COUNT)] = 600) -> dict:
    return await read_safely(read_past_candles, code, interval, before or datetime.now(SEOUL).replace(microsecond=0), count)


@router.get("/stocks")
async def get_stocks(codes: str = "", search: Annotated[str, Query(max_length=30)] = "") -> dict:
    if codes:
        wanted = codes.split(",")
        if len(wanted) > MAX_CODES or not all(len(code) == 6 and code.isascii() and code.isalnum() for code in wanted):
            raise HTTPException(422, f"codes: 종목코드 여섯 자리를 쉼표로 이어 {MAX_CODES}개까지 넣으세요.")
        return {"stocks": await read_safely(read_stocks, wanted)}
    return {"stocks": await read_safely(search_stocks, search)}


@router.get("/indices")
async def get_indices() -> dict:
    return {"indices": await read_safely(read_indices)}


@router.get("/orderbook")
async def get_orderbook(code: Code, at: Moment) -> dict:
    return {"book": await read_safely(read_orderbook_at, code, at)}
