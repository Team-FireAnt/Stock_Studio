"""지난 시세, 종목 정보, 뉴스, 공시를 ClickHouse에서 읽는다.

시세 서버는 이 파일의 함수를 정해진 스레드(기본 하나)에서만 부른다. 그래서 차트의 지난 봉을 많이 물어도
ClickHouse의 CPU를 1개까지만 쓴다(명세 "서버 나누기"). 한 번 읽은 달은 기억해 두고, 1분봉이 새로 저장되면 잊는다.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np

from market_data import db, intervals
from market_data.bar_files import MINUTE_BAR
from market_data.config import Config
from market_data.intervals import INDEX_BAR, STOCK_BAR
from market_data.minute_bars import make_bars
from shared import clock, market_calendar

log = logging.getLogger(__name__)

INDEX_CODES = {"KOSPI": "001", "KOSDAQ": "301"}
DISCLOSED_AHEAD_DAYS = 10  # 저녁 공시는 접수일이 다음 영업일이다. 연휴 때 8일 뒤로 적힌 적이 있다

TICK = np.dtype([("t", "<u4"), ("price", "<u4"), ("volume", "<u4"), ("cum_volume", "<u8"), ("side", "i1"), ("nxt", "u1")])
_TICK_COLUMNS = "toUInt32(ts), price, volume, cum_volume, side, toUInt8(venue = 'NXT')"
_CHANGE_IN_RAW = r"""toInt64OrNull(extract(raw, '"change"\\s*:\\s*"?(\\d+)')) * transform(extract(raw, '"sign"\\s*:\\s*"?(\\d)'), ['1', '2', '3', '4', '5'], [1, 1, 0, -1, -1], NULL)"""
_MINUTE = np.dtype([("time", "<u4"), ("bar_close_time", "<u4"), ("open", "<i8"), ("high", "<i8"), ("low", "<i8"), ("close", "<i8"), ("volume", "<i8"), ("traded_value", "<i8"), ("prev_close", "<i8"), ("session", "u1")])
_DAILY = np.dtype([("day", "<u2"), ("open", "<i8"), ("high", "<i8"), ("low", "<i8"), ("close", "<i8"), ("volume", "<i8"), ("traded_value", "<i8"), ("prev_close", "<i8")])
_INDEX_VALUE = np.dtype([("t", "<u4"), ("price", "<f8"), ("change", "<f8")])
_INDEX_DAY = np.dtype([("t", "<u4"), ("price", "<f8"), ("change", "<f8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8")])


@dataclass(frozen=True)
class Company:
    code: str
    name: str
    market: str | None  # KOSPI | KOSDAQ
    sector: str | None = None
    summary: str | None = None
    founded: str | None = None
    ceo: str | None = None
    homepage: str | None = None
    listed_shares: int | None = None


@dataclass(frozen=True)
class YearRange:
    """앞선 1년의 일봉에서 뽑은 값. 오늘은 들어 있지 않다."""

    high: int
    low: int
    prev_volume: int


@dataclass(frozen=True)
class Article:
    """뉴스나 공시 하나."""

    t: int
    title: str
    link: str
    press: str | None = None


@dataclass(frozen=True)
class DayMarks:
    """그날 종목마다의 뉴스와 공시. 늦은 것부터."""

    articles: dict[str, list[Article]]
    complete: bool  # 뉴스와 공시를 둘 다 받고 있는지. 아니면 여기 없는 종목에 아무 일도 없었다고 말할 수 없다


class History:
    def __init__(self, config: Config, threads: int = 1) -> None:
        self.config = config
        self.client = db.connect(config, threads=threads)
        self.day = market_calendar.latest_trading_day(clock.now())  # 이날부터는 메모리에 있다. 여기서는 그 앞날만 읽는다
        self.ready: dict[date, int] = {}  # 1분봉 저장이 끝난 날과 봉 수
        self._version = ""
        self._cache = _Cache(max_bytes=160_000_000)

    def close(self) -> None:
        self.client.close()

    # --- 어느 날이 있나 ---

    def refresh(self, day: date) -> bool:
        """저장이 끝난 날을 다시 읽는다. 바뀌었으면 기억해 둔 봉을 잊고 참을 돌려준다."""
        rows = self.client.query("SELECT day, bars, toUnixTimestamp(saved) FROM candles_minute_days FINAL ORDER BY day").result_rows
        version = f"{day}:{len(rows)}:{max((row[2] for row in rows), default=0)}"
        if version == self._version:
            return False
        self.day, self.ready, self._version = day, {row[0]: int(row[1]) for row in rows}, version
        self._cache.clear()
        return True

    def first_day(self) -> date | None:
        """분봉을 줄 수 있는 첫날. 체결을 처음부터 훑지 않게, 표의 조각에 적혀 있는 첫 시각부터 하루씩 본다."""

        def read() -> date | None:
            saved = next(iter(self.ready), None)
            rows = self.client.query("SELECT min(min_time) FROM system.parts WHERE database = currentDatabase() AND table = 'ticks_trade' AND active HAVING count() > 0").result_rows
            for day in market_calendar.trading_days(rows[0][0].date(), self.day) if rows else []:
                if saved and saved <= day:
                    break
                if self.has_ticks(day):
                    return day
            return saved

        return self._cache.get(("first_day",), read)

    def has_ticks(self, day: date) -> bool:
        def read() -> bool:
            sql = "SELECT 1 FROM ticks_trade WHERE ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3) AND cum_volume > 0 LIMIT 1"
            return bool(self.client.query(sql, parameters=_day_range(day)).result_rows)

        return self._cache.get(("has_ticks", day), read) if day < self.day else read()

    def known_days(self, first: date, last: date) -> list[tuple[date, bool]]:
        """분봉이나 체결이 있는 거래일과, 1분봉 저장이 끝났는지."""
        start = self.first_day()
        if start is None:
            return []
        days = market_calendar.trading_days(max(first, start), min(last, self.day))
        return [(day, day in self.ready) for day in days if day in self.ready or self.has_ticks(day)]

    # --- 분봉 ---

    def minutes(self, code: str, day: date) -> np.ndarray:
        """그날의 1분봉. 저장이 끝나지 않은 날은 체결로 만든다."""
        month = self.month(code, day.year, day.month)
        begin = clock.day_start(day)
        first, last = np.searchsorted(month["t"], [begin + 1, begin + 86_400], side="left")
        return month[first:last]

    def month(self, code: str, year: int, month: int) -> np.ndarray:
        """한 달의 1분봉. 메모리에 있는 날(self.day)부터는 뺀다."""

        def read() -> np.ndarray:
            first = date(year, month, 1)
            last = min(date(year + month // 12, month % 12 + 1, 1), self.day) - timedelta(days=1)
            if last < first:
                return np.zeros(0, STOCK_BAR)
            minutes = self._saved_minutes(code, first, last)
            start = self.first_day()
            missing = [day for day in market_calendar.trading_days(max(first, start or last), last) if day not in self.ready and self.has_ticks(day)]
            if missing:
                saved = np.isin((minutes["time"] + intervals.KST) // intervals.DAY, [db.day_number(day) for day in missing], invert=True)
                minutes = np.concatenate([minutes[saved], *(self._minutes_from_ticks(code, day) for day in missing)])
                minutes = minutes[np.argsort(minutes["time"], kind="stable")]
            return intervals.from_minutes(minutes)

        return self._cache.get(("month", code, year, month), read)

    def _saved_minutes(self, code: str, first: date, last: date) -> np.ndarray:
        sql = """SELECT toUInt32(time), toUInt32(bar_close_time), open, high, low, close, volume, traded_value, ifNull(prev_close, -1),
                        toUInt8(indexOf(['pre', 'regular', 'after'], session) - 1)
                 FROM candles_minute FINAL
                 WHERE code = {code:String} AND time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) ORDER BY time"""
        rows = db.select_rows(self.client, sql, _MINUTE, {"code": code, "a": clock.day_start(first), "b": clock.day_start(last + timedelta(days=1))})
        minutes = np.zeros(len(rows), MINUTE_BAR)
        for name in MINUTE_BAR.names or ():
            minutes[name] = rows[name]
        return minutes

    def _minutes_from_ticks(self, code: str, day: date) -> np.ndarray:
        ticks = self.day_ticks([code], day).get(code)
        if ticks is None:
            return np.zeros(0, MINUTE_BAR)
        return make_bars(ticks["t"].astype("i8"), ticks["price"], ticks["volume"], ticks["cum_volume"], self.previous_closes(day, [code]).get(code))

    def months_back(self, before: float) -> Iterable[tuple[int, int]]:
        """before가 든 달부터 분봉이 있는 첫 달까지 거꾸로."""
        start = self.first_day()
        if start is None:
            return
        day = min(clock.to_kst(max(before - 1, 0)).date(), self.day)
        year, month = day.year, day.month
        while (year, month) >= (start.year, start.month):
            yield year, month
            year, month = (year - 1, 12) if month == 1 else (year, month - 1)

    # --- 일봉 ---

    def days(self, code: str) -> np.ndarray:
        """self.day 앞까지의 일봉 전부. 일봉 표에 아직 없는 날은 분봉이나 체결로 만들어 잇는다."""

        def read() -> np.ndarray:
            sql = """SELECT day, open, high, low, close, volume, traded_value, ifNull(prev_close, -1) FROM candles_day FINAL
                     WHERE code = {code:String} AND day < {day:Date} AND low > 0 ORDER BY day"""
            rows = db.select_rows(self.client, sql, _DAILY, {"code": code, "day": self.day})
            bars = np.zeros(len(rows), STOCK_BAR)
            bars["t"] = rows["day"].astype("i8") * intervals.DAY - intervals.KST + intervals.CLOSE
            bars["value"], bars["cum_volume"], bars["session"] = rows["traded_value"], rows["volume"], intervals.UNKNOWN
            for name in ("open", "high", "low", "close", "volume", "prev_close"):
                bars[name] = rows[name]
            after = db.from_day_number(rows["day"][-1]) if len(rows) else (self.first_day() or self.day) - timedelta(days=1)
            found = [bars]
            for day, _ in self.known_days(after + timedelta(days=1), self.day - timedelta(days=1)):
                previous = found[-1]["close"][-1] if len(found[-1]) else intervals.UNKNOWN
                one = intervals.daily_bar(self.minutes(code, day), previous)
                if len(one):
                    found.append(one)
            return np.concatenate(found)

        return self._cache.get(("days", code), read)

    # --- 지수 ---

    def index_day(self, name: str, day: date) -> np.ndarray:
        """그날 들어온 지수 값(t, price, change)."""
        sql = """SELECT toUInt32(ts), price, change FROM market_index
                 WHERE code = {code:String} AND ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3) AND price > 0 ORDER BY ts, recv_ts"""
        return db.select_rows(self.client, sql, _INDEX_VALUE, {"code": INDEX_CODES[name], **_day_range(day)})

    def index_since(self, name: str, since: float) -> np.ndarray:
        """since부터 지금까지 들어온 지수 값. 시험할 때 시계보다 앞선 줄이 남아 있어도 읽지 않는다."""
        sql = """SELECT toUInt32(ts), price, change FROM market_index
                 WHERE code = {code:String} AND ts >= toDateTime64({a:UInt32}, 3) AND ts <= toDateTime64({b:UInt32}, 3) AND price > 0 ORDER BY ts, recv_ts"""
        return db.select_rows(self.client, sql, _INDEX_VALUE, {"code": INDEX_CODES[name], "a": int(since), "b": int(clock.now()) + 1})

    def index_month(self, name: str, year: int, month: int) -> np.ndarray:
        def read() -> np.ndarray:
            first, following = date(year, month, 1), date(year + month // 12, month % 12 + 1, 1)
            sql = """SELECT toUInt32(ts), price, change FROM market_index
                     WHERE code = {code:String} AND ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3) AND price > 0 ORDER BY ts, recv_ts"""
            values = db.select_rows(self.client, sql, _INDEX_VALUE, {"code": INDEX_CODES[name], "a": clock.day_start(first), "b": clock.day_start(min(following, self.day))})
            midnight = intervals.day_start(values["t"].astype("i8"))
            starts = np.flatnonzero(np.diff(midnight, prepend=-1))
            parts = [index_minutes(part) for part in np.split(values, starts[1:])] if len(values) else []
            return np.concatenate(parts) if parts else np.zeros(0, INDEX_BAR)

        return self._cache.get(("index_month", name, year, month), read)

    def index_days(self, name: str) -> np.ndarray:
        """self.day 앞까지의 지수 일봉. 날마다 마지막 줄이 그날의 값이다."""

        def read() -> np.ndarray:
            sql = """SELECT toUInt32(ts), price, change, open, high, low FROM market_index WHERE code = {code:String} AND ts < toDateTime64({b:UInt32}, 3) AND price > 0
                     ORDER BY ts DESC, recv_ts DESC LIMIT 1 BY toDate(ts)"""
            rows = db.select_rows(self.client, sql, _INDEX_DAY, {"code": INDEX_CODES[name], "b": clock.day_start(self.day)})[::-1]
            return index_day_bars(rows)

        return self._cache.get(("index_days", name), read)

    def last_index_day(self, day: date) -> date | None:
        """day까지 지수가 들어온 마지막 날."""
        rows = self.client.query("SELECT max(ts) FROM market_index WHERE code = '001' AND ts < toDateTime64({b:UInt32}, 3) HAVING count() > 0", parameters=_day_range(day)).result_rows
        return rows[0][0].date() if rows else None

    # --- 체결 ---

    def day_ticks(self, codes: Sequence[str], day: date) -> dict[str, np.ndarray]:
        """그날 체결 전부. 종목마다 누적 거래량 순서다."""
        shape = np.dtype([("symbol", "S6"), *TICK.descr])
        sql = f"""SELECT toFixedString(symbol, 6), {_TICK_COLUMNS} FROM ticks_trade
                  WHERE symbol IN {{codes:Array(String)}} AND ts >= toDateTime64({{a:UInt32}}, 3) AND ts < toDateTime64({{b:UInt32}}, 3) AND cum_volume > 0
                  ORDER BY symbol, cum_volume"""
        rows = db.select_rows(self.client, sql, shape, {"codes": list(codes), **_day_range(day)})
        found: dict[str, np.ndarray] = {}
        starts = np.flatnonzero(rows["symbol"][1:] != rows["symbol"][:-1]) + 1
        for part in np.split(rows, starts) if len(rows) else []:
            ticks = np.zeros(len(part), TICK)
            for name in TICK.names or ():
                ticks[name] = part[name]
            found[part["symbol"][0].decode()] = ticks
        return found

    def ticks(self, code: str, day: date, after: int, until: int | None, count: int) -> np.ndarray:
        """누적 거래량이 after보다 크고 until 이하인 체결 가운데 마지막 count개. 오래된 것부터."""
        upper = "AND cum_volume <= {until:UInt64}" if until is not None else ""
        sql = f"""SELECT {_TICK_COLUMNS} FROM ticks_trade
                  WHERE symbol = {{code:String}} AND ts >= toDateTime64({{a:UInt32}}, 3) AND ts < toDateTime64({{b:UInt32}}, 3) AND cum_volume > {{after:UInt64}} {upper}
                  ORDER BY cum_volume DESC, recv_ts LIMIT 1 BY cum_volume LIMIT {{count:UInt32}}"""
        return db.select_rows(self.client, sql, TICK, {"code": code, "after": after, "until": until or 0, "count": count, **_day_range(day)})[::-1]

    def last_received(self, day: date) -> float | None:
        """DB에 저장된 마지막 체결을 받은 때. 큐를 어디부터 이어 읽을지 정한다."""
        sql = "SELECT max(recv_ts) FROM ticks_trade WHERE ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3) AND source = 'LS' HAVING count() > 0"
        rows = self.client.query(sql, parameters=_day_range(day)).result_rows
        return rows[0][0].timestamp() if rows else None

    def previous_closes(self, day: date, codes: Sequence[str] | None = None) -> dict[str, int | None]:
        """직전 거래일이나 그날에 거래된 종목의 전날 종가. codes를 빼면 모든 종목이다.

        직전 거래일의 KRX 종가다. 없으면(새로 상장했거나 그날을 못 받았을 때) 그날의 기준 가격으로 안다. 그것도 없으면 None이다.
        """
        closes = self.krx_closes(market_calendar.previous_trading_day(day), codes)
        bases = self.base_prices(day, None if codes is None else [code for code in codes if code not in closes])
        return {**bases, **closes}

    def krx_closes(self, day: date, codes: Sequence[str] | None = None) -> dict[str, int]:
        """그날 09:00~15:40의 KRX 마지막 체결가."""

        def read() -> dict[str, int]:
            only = "AND symbol IN {codes:Array(String)}" if codes is not None else ""
            sql = f"""SELECT symbol, argMax(price, cum_volume) FROM ticks_trade
                      WHERE venue = 'KRX' AND ts >= toDateTime64({{a:UInt32}}, 3) AND ts < toDateTime64({{b:UInt32}}, 3) AND cum_volume > 0 {only} GROUP BY symbol"""
            rows = self.client.query(sql, parameters={"a": clock.at(day, 9), "b": clock.at(day, 15, 40), "codes": list(codes or [])}).result_rows
            return {code: int(price) for code, price in rows}

        return {} if codes is not None and not codes else self._cache.get(("krx_closes", day, _key(codes)), read)

    def base_prices(self, day: date, codes: Sequence[str] | None = None) -> dict[str, int | None]:
        """그날 거래된 종목의 기준 가격(첫 체결의 가격 - 전일 대비). 모르면 None이다.

        보통은 전날 종가와 같다. 주식 수가 바뀐 날에는 거래소가 새 주식 수에 맞춘 가격이라고 본다(확인 필요).
        옛 수집기가 넣은 체결은 change가 비어 있어, 그 종목의 첫 체결만 원본(raw)에서 꺼내 읽는다(명세 2번).
        """

        def read() -> dict[str, int | None]:
            when = "ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3) AND cum_volume > 0"
            only = "AND symbol IN {codes:Array(String)}" if codes is not None else ""
            sql = f"SELECT symbol, argMin(toInt64(price) - change, cum_volume) FROM ticks_trade WHERE {when} {only} GROUP BY symbol"
            found: dict[str, int | None] = dict(self.client.query(sql, parameters={**_day_range(day), "codes": list(codes or [])}).result_rows)
            empty = [code for code, price in found.items() if price is None]
            if empty:
                first = f"SELECT symbol, min(cum_volume) FROM ticks_trade WHERE symbol IN {{codes:Array(String)}} AND {when} AND source = 'LS' GROUP BY symbol"
                sql = f"""SELECT symbol, any(toInt64(price) - {_CHANGE_IN_RAW}) FROM ticks_trade
                          PREWHERE symbol IN {{codes:Array(String)}} AND {when} AND (symbol, cum_volume) IN ({first}) GROUP BY symbol"""
                found |= dict(self.client.query(sql, parameters={**_day_range(day), "codes": empty}).result_rows)
            return found

        return {} if codes is not None and not codes else self._cache.get(("base_prices", day, _key(codes)), read)

    # --- 종목 ---

    def companies(self) -> dict[str, Company]:
        rows = self.client.query("SELECT code, name, market, sector, summary, founded, ceo, homepage, listed_shares FROM stock_info FINAL ORDER BY code").result_rows
        return {row[0]: Company(row[0], row[1], row[2], row[3], row[4], row[5].isoformat() if row[5] else None, *row[6:]) for row in rows}

    def year_ranges(self, day: date) -> dict[str, YearRange]:
        sql = """SELECT code, max(high), min(low), argMax(volume, day) FROM candles_day FINAL WHERE day >= {a:Date} AND day < {b:Date} AND low > 0 GROUP BY code"""
        rows = self.client.query(sql, parameters={"a": day - timedelta(days=365), "b": day}).result_rows
        return {code: YearRange(int(high), int(low), int(volume)) for code, high, low, volume in rows}

    def usual_volumes(self, day: date) -> tuple[list[str], np.ndarray]:
        """평소 누적 거래량. (종목들, [종목, 08:00부터의 분 0~720])이고 값은 그 분까지의 평균이다."""
        days = [ready for ready in self.ready if ready < day][-self.config.usual_days :]
        if not days:
            return [], np.zeros((0, 721))
        sql = """SELECT code, toUInt32(intDiv(toUInt32(bar_close_time) - toUInt32(toStartOfDay(bar_close_time)), 60) - 480) AS minute, sum(volume), uniqExact(toDate(time))
                 FROM candles_minute WHERE time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) AND toDate(time) IN {days:Array(Date)} GROUP BY code, minute"""
        parameters = {"a": clock.day_start(days[0]), "b": clock.day_start(days[-1] + timedelta(days=1)), "days": days}
        rows = self.client.query(sql, parameters=parameters).result_rows
        codes = sorted({row[0] for row in rows})
        position = {code: i for i, code in enumerate(codes)}
        volume, seen = np.zeros((len(codes), 721)), np.zeros(len(codes))
        for code, minute, total, count in rows:
            if 0 <= minute <= 720:
                volume[position[code], minute] += total
                seen[position[code]] = max(seen[position[code]], count)
        return codes, np.cumsum(volume, axis=1) / np.maximum(seen, 1)[:, None]

    # --- 호가 ---

    def books(self, codes: Sequence[str], since: float, until: float) -> list[tuple[Any, ...]]:
        """종목마다 since~until의 마지막 호가: (종목, t, 매도 가격, 매도 잔량, 매수 가격, 매수 잔량, 총 매도, 총 매수)."""
        sql = """SELECT symbol, toUInt32(ts), ask_prices, ask_volumes, bid_prices, bid_volumes, total_ask_volume, total_bid_volume FROM ticks_orderbook
                 WHERE symbol IN {codes:Array(String)} AND ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3)
                 ORDER BY ts DESC, recv_ts DESC LIMIT 1 BY symbol"""
        return list(self.client.query(sql, parameters={"codes": list(codes), "a": int(since), "b": int(until) + 1}).result_rows)

    # --- 뉴스와 공시 ---

    def news(self, code: str | None, first: float, last: float, limit: int) -> list[Article]:
        """first부터 last까지의 기사. 늦은 것부터."""
        chosen = "AND link IN (SELECT link FROM news_mentions WHERE symbol = {code:String} AND pub_ts >= toDateTime64({a:UInt32}, 0) AND pub_ts <= toDateTime64({b:UInt32}, 0))" if code else ""
        sql = f"""SELECT toUInt32(pub_ts), title, link, domain(originallink) FROM news_articles FINAL
                  WHERE pub_ts >= toDateTime64({{a:UInt32}}, 0) AND pub_ts <= toDateTime64({{b:UInt32}}, 0) {chosen} ORDER BY pub_ts DESC, link LIMIT {{limit:UInt32}}"""
        press = self._press()
        rows = self.client.query(sql, parameters={"code": code or "", "a": int(max(first, 0)), "b": int(last), "limit": limit}).result_rows
        return [Article(t, title, link, press.get(host)) for t, title, link, host in rows]

    def _press(self) -> dict[str, str]:
        return self._cache.get(("press",), lambda: dict(self.client.query("SELECT host, name FROM news_press FINAL").result_rows))

    def news_known_from(self) -> int | None:
        return self._first_time("SELECT toUInt32(min(pub_ts)) FROM news_articles HAVING count() > 0")

    def disclosures(self, code: str | None, first: float, last: float, limit: int) -> list[Article]:
        """first부터 last까지 알려진 공시. 늦은 것부터. DART는 접수 시각을 주지 않아서, 나중에 받은 것은 그날이 끝날 때 알려진 것으로 본다.

        저녁에 낸 공시는 접수일이 다음 영업일로 적히므로, 받은 때가 범위 안이면 접수일이 뒤여도 준다."""
        chosen = "AND stock_code = {code:String}" if code else ""
        sql = f"""SELECT if(live = 1, toUInt32(recv_ts), least(toUInt32(recv_ts), toUInt32(toDateTime(rcept_dt + 1)) - 1)) AS t, report_nm, rcept_no FROM dart_disclosures FINAL
                  WHERE rcept_dt >= toDate(toDateTime({{a:UInt32}})) AND rcept_dt <= toDate(toDateTime({{b:UInt32}})) + {DISCLOSED_AHEAD_DAYS} {chosen} AND t >= {{a:UInt32}} AND t <= {{b:UInt32}}
                  ORDER BY t DESC, seq DESC LIMIT {{limit:UInt32}}"""
        rows = self.client.query(sql, parameters={"code": code or "", "a": int(max(first, 0)), "b": int(last), "limit": limit}).result_rows
        return [Article(t, title, self._disclosure_link(number)) for t, title, number in rows]

    def _disclosure_link(self, number: str) -> str:
        if self.config.is_sample:  # 지어낸 번호로 진짜 DART를 열지 않는다
            return f"https://example.com/disclosures/{number}"
        return f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={number}"

    def disclosures_known_from(self) -> int | None:
        return self._first_time("SELECT toUInt32(toDateTime(min(rcept_dt))) FROM dart_disclosures HAVING count() > 0")

    def _first_time(self, sql: str) -> int | None:
        rows = self.client.query(sql).result_rows
        return int(rows[0][0]) if rows else None

    def day_marks(self, day: date, until: float) -> DayMarks:
        """그날 종목마다의 뉴스와 공시."""
        begin = clock.day_start(day)
        end = min(until, begin + intervals.DAY - 1)
        complete = self.news_known_from() is not None and self.disclosures_known_from() is not None
        found: dict[str, list[Article]] = {}
        if end < begin:
            return DayMarks(found, complete)
        sql = """SELECT symbol, toUInt32(m.pub_ts), a.title, m.link FROM (SELECT * FROM news_mentions FINAL WHERE pub_ts >= toDateTime64({a:UInt32}, 0) AND pub_ts <= toDateTime64({b:UInt32}, 0)) AS m
                 INNER JOIN (SELECT link, title FROM news_articles FINAL WHERE pub_ts >= toDateTime64({a:UInt32}, 0) AND pub_ts <= toDateTime64({b:UInt32}, 0)) AS a ON a.link = m.link"""
        for code, t, title, link in self.client.query(sql, parameters={"a": begin, "b": int(end)}).result_rows:
            found.setdefault(code, []).append(Article(t, title, link))
        sql = f"""SELECT stock_code, if(live = 1, toUInt32(recv_ts), least(toUInt32(recv_ts), toUInt32(toDateTime(rcept_dt + 1)) - 1)) AS t, report_nm, rcept_no
                 FROM dart_disclosures FINAL WHERE rcept_dt >= {{day:Date}} AND rcept_dt <= {{day:Date}} + {DISCLOSED_AHEAD_DAYS} AND stock_code != '' AND t >= {{a:UInt32}} AND t <= {{b:UInt32}}"""
        for code, t, title, number in self.client.query(sql, parameters={"day": day, "a": begin, "b": int(end)}).result_rows:
            found.setdefault(code, []).append(Article(t, title, self._disclosure_link(number)))
        for articles in found.values():
            articles.sort(key=lambda article: article.t, reverse=True)
        return DayMarks(found, complete)


def index_minutes(values: np.ndarray) -> np.ndarray:
    """하루치 지수 값으로 1분봉을 만든다."""
    if not len(values):
        return np.zeros(0, INDEX_BAR)
    prev_close = round(float(values["price"][-1] - values["change"][-1]), 2)
    return intervals.index_bars(values["t"].astype("i8"), values["price"], prev_close)


def index_day_bars(rows: np.ndarray) -> np.ndarray:
    # LS가 시가, 고가, 저가를 주지 않은 날은 0이다. 그때는 종가로 채운다
    opened, high, low = (np.where(rows[name] > 0, rows[name], rows["price"]) for name in ("open", "high", "low"))
    return intervals.index_days(rows["t"].astype("i8"), opened, high, low, rows["price"], np.round(rows["price"] - rows["change"], 2))


def _day_range(day: date) -> dict[str, int]:
    begin = clock.day_start(day)
    return {"a": begin, "b": begin + intervals.DAY}


def _key(codes: Sequence[str] | None) -> tuple[str, ...] | None:
    return None if codes is None else tuple(codes)


class _Cache:
    """오래 안 쓴 것부터 버린다. 배열은 크기를 재고, 나머지는 작다고 본다."""

    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        self.used = 0
        self._items: OrderedDict[tuple[Any, ...], tuple[Any, int]] = OrderedDict()

    def get(self, key: tuple[Any, ...], read: Any) -> Any:
        if key in self._items:
            self._items.move_to_end(key)
            return self._items[key][0]
        value = read()
        size = value.nbytes if isinstance(value, np.ndarray) else 1_000
        self._items[key] = (value, size)
        self.used += size
        while self.used > self.max_bytes and len(self._items) > 1:
            _, (_, dropped) = self._items.popitem(last=False)
            self.used -= dropped
        return value

    def clear(self) -> None:
        self._items.clear()
        self.used = 0
