"""LS에서 받아 둔 옛 일봉과 1분봉을 우리 표로 옮긴다(명세 2번 "처음 한 번 채울 것"). 사람이 한 번 돌린다. 장중에는 돌지 않는다.

    python -m market_data.old_bars                                      2026-01-02부터 2026-12-24까지
    python -m market_data.old_bars --from 2026-03-02 --to 2026-03-31    그 사이만
    python -m market_data.old_bars --again                              이미 끝난 날도 다시 옮긴다

도중에 멈췄으면 다시 돌린다. 끝난 날은 건너뛴다. 하는 순서는 이렇다.

1. 주식 수가 바뀐 날을 찾아 적는다. 봉보다 먼저 적어야 그사이의 백테스트가 바뀐 날을 모르고 돌지 않는다.
2. 일봉을 옮긴다. 1월 2일보다 앞의 것도 모두 옮긴다. 차트의 일봉, 주봉, 월봉이 쓴다.
3. 1분봉을 한 달씩, 100종목씩 옮긴다. 견줄 체결이 없으므로 날마다 봉 수가 같은지만 보고, 모두 같은 날만 끝난 날로 적는다.
4. 그 뒤에 체결로 만든 날을 다시 보고 주식 수가 바뀐 날을 찾는다. 옛 봉이 없을 때는 견줄 앞날이 없었다.
5. 백테스트가 읽는 파일로 복사한다.
"""

from __future__ import annotations

import argparse
import logging
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import date, timedelta
from itertools import groupby

import numpy as np

from market_data import config as configuration
from market_data import db, share_changes
from market_data.config import Config
from market_data.minute_store import MarketOpen, MinuteStore, refuse_while_open
from market_data.share_changes import Change
from shared import clock, market_calendar

log = logging.getLogger(__name__)

FIRST_DAY = date(2026, 1, 2)
CLOSE_LOOK_BACK_DAYS = 20  # 전날 종가를 찾는 범위. 긴 연휴가 있다(지금-규칙 3번)

# LS 봉의 표와 칸. 문서로 확인한 이름은 1분봉의 ts, close, volume, value뿐이고 나머지는 짐작이다(확인 필요). 다르면 여기만 고친다.
MINUTES = {"table": "ls_candles_minute", "code": "symbol", "end": "ts", "open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume", "value": "value"}
DAYS = {"table": "ls_candles_daily", "code": "symbol", "day": "ts", "open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume", "value": "value"}

# 봉이 끝난 시각에서 1분을 빼면 시작한 시각이다. 15:30으로 적힌 봉만은 종가 거래라 그대로 15:30에 둔다(지금-규칙 3번).
# 그래서 15:31로 적힌 봉이 따로 있으면 둘이 한 봉이 된다. 거래대금은 백만 원 단위일 때가 있어 원으로 고친다.
_BARS = f"""
    SELECT {MINUTES["code"]} AS code, toUnixTimestamp({MINUTES["end"]}) AS ended, if((ended + 32400) % 86400 = 55800, ended, ended - 60) AS start,
           toDate(toDateTime(start, 'Asia/Seoul')) AS day, intDiv((start + 32400) % 86400, 60) AS minute,
           toInt64({MINUTES["open"]}) AS o, toInt64({MINUTES["high"]}) AS h, toInt64({MINUTES["low"]}) AS l, toInt64({MINUTES["close"]}) AS c, toInt64({MINUTES["volume"]}) AS v,
           toInt64({MINUTES["value"]}) * if({MINUTES["value"]} * 2 < {MINUTES["close"]} * {MINUTES["volume"]}, 1000000, 1) AS amount
    FROM {MINUTES["table"]} FINAL
    WHERE {MINUTES["code"]} IN {{codes:Array(String)}} AND {MINUTES["end"]} >= toDateTime({{a:UInt32}}) AND {MINUTES["end"]} < toDateTime({{b:UInt32}}) AND {MINUTES["volume"]} > 0"""

# 가격이 0 이하인 줄은 뺀다. 거래대금의 단위는 적혀 있지 않아, 천 배 넘게 작을 때만 백만 원 단위로 본다(확인 필요).
_DAILY = f"""
    SELECT {DAYS["code"]} AS code, toDate({DAYS["day"]}) AS day,
           toInt64({DAYS["open"]}) AS o, toInt64({DAYS["high"]}) AS h, toInt64({DAYS["low"]}) AS l, toInt64({DAYS["close"]}) AS c, toInt64({DAYS["volume"]}) AS v,
           toInt64({DAYS["value"]}) * if({DAYS["value"]} * 1000 < {DAYS["close"]} * {DAYS["volume"]}, 1000000, 1) AS amount
    FROM {DAYS["table"]} FINAL
    WHERE {DAYS["code"]} IN {{codes:Array(String)}} AND day <= {{last:Date}} AND least({DAYS["open"]}, {DAYS["high"]}, {DAYS["low"]}, {DAYS["close"]}) > 0"""


class WrongCount(Exception):
    """옮긴 봉의 수가 LS 봉의 수와 다른 날이 있다."""


class OldBars:
    def __init__(self, config: Config, first: date, last: date) -> None:
        self.config = config
        self.store = MinuteStore(config)
        self.client = self.store.client
        self.first, self.last = first, last
        self._check_columns()
        self.codes = self._read_codes()

    def run(self, again: bool = False) -> None:
        self.find_share_changes()
        self.move_days()
        self.move_minutes(again)
        for day in self._finished_days(self.last + timedelta(days=1), market_calendar.latest_trading_day(clock.now())):
            share_changes.update_day(self.store.history, day)
        self.store.copy()

    # --- 1. 주식 수가 바뀐 날 ---

    def find_share_changes(self) -> list[Change]:
        """일봉은 지금 주식 수에 맞춘 가격이고 1분봉은 그때 가격이라, 나눈 값의 높이가 바뀌는 날이 주식 수가 바뀐 날이다."""
        found = []
        shape = np.dtype([("code", "S6"), ("day", "<u2"), ("ratio", "<f8")])
        sql = f"""SELECT toFixedString(m.code, 6), m.day, m.price / d.c
                  FROM (SELECT code, day, argMax(c, start) AS price FROM ({_BARS}) GROUP BY code, day) AS m INNER JOIN ({_DAILY}) AS d ON m.code = d.code AND m.day = d.day
                  ORDER BY m.code, m.day"""
        for codes in self._chunks():
            rows = db.select_rows(self.client, sql, shape, {"codes": codes, "last": self.last, **_between(self.first, self.last)})
            for part in np.split(rows, np.flatnonzero(rows["code"][1:] != rows["code"][:-1]) + 1) if len(rows) else []:
                found += share_changes.find_in_ratios(part["code"][0].decode(), [db.from_day_number(day) for day in part["day"]], part["ratio"].tolist())
        share_changes.save(self.client, found, self.first, self.last, "daily")
        log.info("%s ~ %s: share counts changed %d times. look through share_changes before you rely on it", self.first, self.last, len(found))
        return found

    # --- 2. 일봉 ---

    def move_days(self) -> None:
        """LS의 일봉은 받은 날의 주식 수에 맞춘 가격이다. 그 뒤에 또 바뀐 종목은 지금 주식 수로 한 번 더 맞춘다."""
        sql = f"""INSERT INTO candles_day (code, day, open, high, low, close, volume, traded_value, prev_close)
                  SELECT code, day, o, h, l, c, v, amount, nullIf(lagInFrame(c, 1, 0) OVER (PARTITION BY code ORDER BY day ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING), 0)
                  FROM ({_DAILY})"""
        for codes in self._chunks():
            self.client.command(sql, parameters={"codes": codes, "last": self.last})
        for code, ratio in self.client.query("SELECT code, exp(sum(log(ratio))) FROM share_changes FINAL WHERE day > {last:Date} AND ratio != 1 GROUP BY code", parameters={"last": self.last}).result_rows:
            share_changes.divide_days(self.client, code, self.last, ratio)
        log.info("daily bars until %s of %d stocks moved", self.last, len(self.codes))

    # --- 3. 1분봉 ---

    def move_minutes(self, again: bool = False) -> None:
        finished = set() if again else set(self._finished_days(self.first, self.last))
        days = [day for day in market_calendar.trading_days(self.first, self.last) if day not in finished]
        for _, month in groupby(days, key=lambda day: (day.year, day.month)):
            self._move_month(list(month))

    def _move_month(self, days: list[date]) -> None:
        counts: Counter[date] = Counter()
        wrong: set[date] = set()
        for codes in self._chunks():
            expected, stored = self._move_some(codes, days)
            counts.update(expected)
            wrong |= {day for day in days if expected[day] != stored[day]}
        good = [day for day in days if counts[day] and day not in wrong]
        if good:
            self.client.insert("candles_minute_days", [(day, counts[day]) for day in good], column_names=["day", "bars"], column_type_names=["Date", "UInt64"])
        log.info("%s ~ %s: %d bars of %d days moved", days[0], days[-1], sum(counts[day] for day in good), len(good))
        empty = [day for day in days if not counts[day]]
        if empty:
            log.warning("LS has no bars for these trading days: %s", ", ".join(map(str, empty)))
        if wrong:
            raise WrongCount(f"the number of bars differs on {', '.join(map(str, sorted(wrong)))}. these days are not marked as finished")

    def _move_some(self, codes: Sequence[str], days: Sequence[date]) -> tuple[Counter[date], Counter[date]]:
        """옮기고, 날마다 (LS의 봉 수, 우리 표의 봉 수)를 센다."""
        asked = {"codes": codes, "days": list(days), **_between(days[0], days[-1])}
        wanted = "day IN {days:Array(Date)}"
        sql = f"SELECT day, uniqExact(code, start) FROM ({_BARS}) WHERE {wanted} GROUP BY day"
        expected = Counter(dict(self.client.query(sql, parameters=asked).result_rows))
        # 전날 종가는 앞서 거래된 날에 09:00~15:30에 시작한 마지막 봉의 종가다. 20일보다 앞이면 모르는 것으로 둔다
        sql = f"""INSERT INTO candles_minute (code, time, bar_close_time, session, open, high, low, close, volume, traded_value, prev_close)
                  SELECT bars.code, toDateTime(bars.start), toDateTime(bars.start + 60), multiIf(bars.minute < 540, 'pre', bars.minute < 940, 'regular', 'after'),
                         bars.first, bars.top, bars.bottom, bars.last, bars.total, bars.paid, if(closes.price > 0 AND bars.day - closes.day <= {CLOSE_LOOK_BACK_DAYS}, closes.price, NULL)
                  FROM (SELECT code, day, start, minute, argMin(o, ended) AS first, max(h) AS top, min(l) AS bottom, argMax(c, ended) AS last, sum(v) AS total, sum(amount) AS paid
                        FROM ({_BARS}) WHERE {wanted} GROUP BY code, day, start, minute) AS bars
                  ASOF LEFT JOIN (SELECT code, day, argMax(c, start) AS price FROM ({_BARS}) WHERE minute BETWEEN 540 AND 930 GROUP BY code, day) AS closes
                  ON bars.code = closes.code AND bars.day > closes.day"""
        earlier = clock.day_start(days[0] - timedelta(days=CLOSE_LOOK_BACK_DAYS))
        self.client.command(sql, parameters={**asked, "a": earlier})
        sql = """SELECT toDate(time) AS day, count() FROM candles_minute FINAL
                 WHERE code IN {codes:Array(String)} AND time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) GROUP BY day"""
        return expected, Counter(dict(self.client.query(sql, parameters=asked).result_rows))

    # --- 도우미 ---

    def _check_columns(self) -> None:
        """이름이 짐작과 다르면 아무것도 옮기기 전에 멈추고, 있는 칸을 보여 준다."""
        for names in (MINUTES, DAYS):
            rows = self.client.query("SELECT name FROM system.columns WHERE database = currentDatabase() AND table = {table:String} ORDER BY position", parameters={"table": names["table"]}).result_rows
            found = [row[0] for row in rows]
            missing = [column for key, column in names.items() if key != "table" and column not in found]
            if missing:
                raise SystemExit(f"{names['table']} has no column {', '.join(missing)} (found: {', '.join(found) or 'no such table'}). fix the names at the top of old_bars.py")

    def _read_codes(self) -> list[str]:
        sql = f"SELECT DISTINCT toString({MINUTES['code']}) AS code FROM {MINUTES['table']} UNION DISTINCT SELECT DISTINCT toString({DAYS['code']}) AS code FROM {DAYS['table']}"
        return sorted(row[0] for row in self.client.query(sql).result_rows)

    def _chunks(self) -> Iterator[list[str]]:
        """한 번에 읽을 종목들. 도중에 장이 열리면 멈춘다."""
        for i in range(0, len(self.codes), self.config.minute_chunk):
            refuse_while_open()
            yield self.codes[i : i + self.config.minute_chunk]

    def _finished_days(self, first: date, last: date) -> list[date]:
        sql = "SELECT day FROM candles_minute_days FINAL WHERE day >= {a:Date} AND day <= {b:Date} ORDER BY day"
        return [row[0] for row in self.client.query(sql, parameters={"a": first, "b": last}).result_rows]


def _between(first: date, last: date) -> dict[str, int]:
    return {"a": clock.day_start(first), "b": clock.day_start(last + timedelta(days=1))}


def main() -> None:
    config = configuration.load()
    last = market_calendar.previous_trading_day(date.fromisoformat(config.first_tick_day))
    parser = argparse.ArgumentParser(prog="python -m market_data.old_bars", description="LS에서 받아 둔 옛 봉을 우리 표로 옮긴다")
    parser.add_argument("--from", dest="first", type=date.fromisoformat, default=FIRST_DAY, help=f"1분봉을 옮길 첫날(기본 {FIRST_DAY})")
    parser.add_argument("--to", dest="last", type=date.fromisoformat, default=last, help=f"마지막 날(기본 {last})")
    parser.add_argument("--again", action="store_true", help="이미 끝난 날도 다시 옮긴다")
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        OldBars(config, options.first, options.last).run(options.again)
    except MarketOpen as error:
        raise SystemExit(f"{error}. run it again in the evening. finished days are kept") from None
    except WrongCount as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
