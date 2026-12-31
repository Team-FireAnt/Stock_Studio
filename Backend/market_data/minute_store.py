"""끝난 날의 1분봉을 만들어 저장하고, 확인한 뒤 종목별 파일로 복사한다(명세 2번). 장중에는 돌지 않는다.

    python -m market_data.minute_store                    거래일 저녁마다, 빠진 체결 채우기가 끝나면 저절로
    python -m market_data.minute_store --day 2026-12-30   그날을 한 번(이미 저장한 날도 다시 만든다)
    python -m market_data.minute_store --copy             저장된 1분봉을 파일로만 복사한다. 백테스트 서버가 따로일 때 그쪽에서 돌린다

봉의 거래량 합이 그날 마지막 누적 거래량과 모든 종목에서 같을 때만 끝난 날로 적는다. LS가 준 옛 봉은 old_bars가 옮긴다.
"""

from __future__ import annotations

import argparse
import logging
import signal
import threading
import time
from collections import Counter
from collections.abc import Iterator, Sequence
from datetime import date, datetime, timedelta
from itertools import pairwise

import numpy as np
from clickhouse_connect.driver.client import Client
from clickhouse_connect.driver.exceptions import ClickHouseError

from market_data import bar_files, bar_tables, db, share_changes
from market_data import config as configuration
from market_data.bar_files import MINUTE_BAR
from market_data.collector import EVENING_DONE, moment_of
from market_data.config import Config
from market_data.history import History
from market_data.minute_bars import make_bars
from shared import clock, market_calendar

log = logging.getLogger(__name__)

LOOK_BACK_DAYS = 10  # 켜기 전에 놓친 저녁을 거슬러 찾는 거래일 수
WAIT_SECONDS = 10.0
RETRY_SECONDS = 600.0
TRIES = 3


class WrongVolume(Exception):
    """봉의 거래량 합이 체결의 마지막 누적 거래량과 다른 종목이 있다."""


class MarketOpen(Exception):
    """장중에는 돌지 않는다. 수집기가 쓰는 ClickHouse를 나눠 쓰지 않으려는 것이다."""


class MinuteStore:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.history = History(config, threads=config.history_threads)
        self.client: Client = self.history.client

    # --- 하루 ---

    def store(self, day: date) -> int:
        """그날의 봉을 만들어 넣고 확인한다. 넣은 봉의 수를 돌려준다. 다시 돌리면 같은 봉은 새 값으로 바뀐다."""
        refuse_while_open()
        started = time.monotonic()
        last_volumes = self._last_volumes(day)
        codes = sorted(last_volumes)
        count, daily = 0, []
        for i in range(0, len(codes), self.config.minute_chunk):  # 나눠 해야 수집기가 쓰는 ClickHouse가 밀리지 않는다
            bars = self._make(codes[i : i + self.config.minute_chunk], day)
            bar_tables.insert_minutes(self.client, {code: [found] for code, found in bars.items()})
            daily += [bar_tables.daily_row(code, day, found) for code, found in bars.items()]
            count += sum(map(len, bars.values()))
        self._check(day, last_volumes)
        share_changes.update_day(self.history, day)  # 끝난 날로 적기 전에 한다. 적은 뒤에는 백테스트가 바로 쓴다
        self._insert_days(day, daily)
        self.client.insert("candles_minute_days", [(day, count)], column_names=["day", "bars"], column_type_names=["Date", "UInt64"])
        log.info("%s: %d bars of %d stocks stored in %.1f seconds", day, count, len(codes), time.monotonic() - started)
        return count

    def _last_volumes(self, day: date) -> dict[str, int]:
        sql = "SELECT symbol, max(cum_volume) FROM ticks_trade WHERE ts >= toDateTime64({a:UInt32}, 3) AND ts < toDateTime64({b:UInt32}, 3) AND cum_volume > 0 GROUP BY symbol"
        begin = clock.day_start(day)
        return {code: int(volume) for code, volume in self.client.query(sql, parameters={"a": begin, "b": begin + 86_400}).result_rows}

    def _make(self, codes: list[str], day: date) -> dict[str, np.ndarray]:
        closes = self.history.previous_closes(day, codes)
        ticks_of = self.history.day_ticks(codes, day)
        return {code: make_bars(ticks["t"].astype("i8"), ticks["price"], ticks["volume"], ticks["cum_volume"], closes.get(code)) for code, ticks in ticks_of.items()}

    def _check(self, day: date, last_volumes: dict[str, int]) -> None:
        """넣은 것을 DB에서 다시 읽어 견준다. 만든 것이 맞아도 덜 들어갔을 수 있어서다."""
        begin = clock.day_start(day)
        sql = "SELECT code, sum(volume) FROM candles_minute FINAL WHERE time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) GROUP BY code"
        stored = {code: int(volume) for code, volume in self.client.query(sql, parameters={"a": begin, "b": begin + 86_400}).result_rows}
        wrong = [code for code in stored.keys() | last_volumes.keys() if stored.get(code) != last_volumes.get(code)]
        if wrong:
            raise WrongVolume(f"{day}: volumes do not add up for {len(wrong)} stocks ({', '.join(sorted(wrong)[:5])})")

    def _insert_days(self, day: date, daily: list[np.ndarray]) -> None:
        """일봉 한 줄씩. prev_close는 바로 앞 일봉의 종가다."""
        if not daily:
            return
        rows = np.concatenate(daily)
        sql = "SELECT code, argMax(close, day) FROM candles_day FINAL WHERE day < {day:Date} GROUP BY code"
        closes = {code: int(close) for code, close in self.client.query(sql, parameters={"day": day}).result_rows}
        rows["prev_close"] = [closes.get(code.decode(), -1) for code in rows["code"]]
        bar_tables.insert_days(self.client, rows)

    # --- 파일 ---

    def copy(self) -> list[date]:
        """끝난 날 가운데 파일에 없거나 그 뒤에 고친 날을 복사한다. 저장한 때는 초까지만 있어서, 방금 저장한 날은 부르는 쪽이 바로 복사한다."""
        self._copy_share_changes()
        days = dict(self.client.query("SELECT day, toUnixTimestamp(saved) FROM candles_minute_days FINAL ORDER BY day").result_rows)
        copied = bar_files.copied_at(self.config.bars)
        old = [day for day, saved in days.items() if copied.get(day, -1) < saved]
        for group in _group_days(old):
            self._copy_days(group, days)
        return old

    def copy_day(self, day: date) -> None:
        self._copy_share_changes()
        self._copy_days([day], dict(self.client.query("SELECT day, toUnixTimestamp(saved) FROM candles_minute_days FINAL WHERE day = {day:Date}", parameters={"day": day}).result_rows))

    def _copy_days(self, days: Sequence[date], saved: dict[date, int]) -> None:
        """같은 달의 이어진 거래일들. 표를 읽어 쓴다. 이 프로그램이 만든 것이 메모리에 있어도 쓰지 않는다. 다른 서버에서 돌려도 똑같게 하려는 것이다."""
        when = {"a": clock.day_start(days[0]), "b": clock.day_start(days[-1] + timedelta(days=1))}
        codes = [row[0] for row in self.client.query("SELECT DISTINCT code FROM candles_minute WHERE time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) ORDER BY code", parameters=when).result_rows]
        for i in range(0, len(codes), self.config.minute_chunk):
            sql = """SELECT toFixedString(code, 6), toInt64(toUInt32(time)), toInt64(toUInt32(bar_close_time)), open, high, low, close, volume, traded_value, ifNull(prev_close, -1),
                            toInt8(indexOf(['pre', 'regular', 'after'], session) - 1)
                     FROM candles_minute FINAL WHERE code IN {codes:Array(String)} AND time >= toDateTime({a:UInt32}) AND time < toDateTime({b:UInt32}) ORDER BY code, time"""
            rows = db.select_rows(self.client, sql, np.dtype([("code", "S6"), *MINUTE_BAR.descr]), {**when, "codes": codes[i : i + self.config.minute_chunk]})
            starts = np.flatnonzero(rows["code"][1:] != rows["code"][:-1]) + 1
            bars = {}
            for part in np.split(rows, starts) if len(rows) else []:
                one = bars[part["code"][0].decode()] = np.zeros(len(part), MINUTE_BAR)
                for name in MINUTE_BAR.names or ():
                    one[name] = part[name]
            bar_files.write_bars(bars, days[0], days[-1], self.config.bars)
        for day in days:
            bar_files.mark_days([day], self.config.bars, saved.get(day))
        log.info("%s: copied %d stocks to files", f"{days[0]} ~ {days[-1]}" if len(days) > 1 else days[0], len(codes))

    def _copy_share_changes(self) -> None:
        """봉보다 먼저 복사한다. 봉만 먼저 있으면 그사이의 백테스트가 바뀐 날을 모르고 돈다."""
        changes = share_changes.read(self.client)
        if changes != bar_files.share_changes(self.config.bars):
            bar_files.write_share_changes(changes, self.config.bars)

    # --- 저녁마다 ---

    def due_days(self) -> list[date]:
        """저장할 때가 된 날. 오늘은 저녁 채우기가 끝났거나 기다릴 시간이 지났을 때만이다."""
        now = clock.now()
        if market_calendar.session_at(now) != "closed":
            return []
        last = market_calendar.latest_trading_day(now)
        self.history.refresh(last + timedelta(days=1))
        first = max(last - timedelta(days=LOOK_BACK_DAYS * 2), date.fromisoformat(self.config.first_tick_day))
        days = market_calendar.trading_days(first, last)[-LOOK_BACK_DAYS:]
        return [day for day in days if day not in self.history.ready and self.history.has_ticks(day) and self._is_settled(day, now)]

    def _is_settled(self, day: date, now: float) -> bool:
        if now >= moment_of(day, self.config.evening_until):
            return True
        found = self.client.query("SELECT 1 FROM market_state FINAL WHERE name = {name:String}", parameters={"name": f"{EVENING_DONE}:{day}"}).result_rows
        return bool(found)


def refuse_while_open() -> None:
    if market_calendar.session_at(clock.now()) != "closed":
        raise MarketOpen("refused: minute bars are not stored between 08:00 and 20:00")


def _group_days(days: Sequence[date]) -> Iterator[list[date]]:
    """같은 달에서 이어진 거래일끼리 묶는다. 한 달을 한 파일에 쓰므로, 묶어서 쓰면 같은 파일을 날마다 다시 쓰지 않는다."""
    group = list(days[:1])
    for before, day in pairwise(days):
        if day.month != before.month or market_calendar.next_trading_day(before) != day:
            yield group
            group = []
        group.append(day)
    if group:
        yield group


def run(config: Config, stop: threading.Event) -> None:
    store: MinuteStore | None = None
    failures: Counter[date] = Counter()
    wait_until: dict[date, float] = {}
    while not stop.is_set():
        try:
            store = store or MinuteStore(config)
            for day in store.due_days():
                if failures[day] >= TRIES or time.monotonic() < wait_until.get(day, 0.0):
                    continue
                try:
                    store.store(day)
                    store.copy_day(day)
                except MarketOpen:
                    break
                except WrongVolume as error:
                    failures[day] += 1
                    wait_until[day] = time.monotonic() + RETRY_SECONDS
                    log.error("ALERT %s. the day is not marked as finished", error)
            store.copy()
        except (ClickHouseError, OSError) as error:
            log.warning("cannot reach ClickHouse: %s", type(error).__name__)
        stop.wait(WAIT_SECONDS)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m market_data.minute_store", description="끝난 날의 1분봉을 저장하고 파일로 복사한다")
    parser.add_argument("--day", type=date.fromisoformat, help="이날을 지금 한 번 저장한다")
    parser.add_argument("--copy", action="store_true", help="저장된 1분봉을 파일로만 복사한다")
    options = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    config = configuration.load()
    if options.day or options.copy:
        store = MinuteStore(config)
        if options.day:
            try:
                store.store(options.day)
                store.copy_day(options.day)
            except (WrongVolume, MarketOpen) as error:
                raise SystemExit(str(error)) from None
        store.copy()
        return
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    log.info("waiting for the evening (now %s)", datetime.fromtimestamp(clock.now(), clock.KST).strftime("%Y-%m-%d %H:%M"))
    run(config, stop)


if __name__ == "__main__":
    main()
