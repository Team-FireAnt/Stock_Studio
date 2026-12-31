"""오늘의 시세를 메모리에 둔다(명세 4번). 큐에서 읽은 체결로 1분봉과 현재가를 고친다.

켤 때는 그날 체결을 DB에서 읽고, DB의 마지막 체결보다 10분 앞부터 큐를 이어 읽는다. 겹치는 것은 누적 거래량으로 거른다.
여기에만 있는 데이터는 없다. 언제 꺼도 DB와 큐로 되살아난다.
"""

from __future__ import annotations

import asyncio
import logging
from bisect import bisect_right
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import NamedTuple

import numpy as np
from clickhouse_connect.driver.exceptions import ClickHouseError

from market_data import intervals, tick_queue
from market_data.config import Config
from market_data.coverage import Coverage
from market_data.history import History
from market_data.intervals import STOCK_BAR
from market_data.minute_bars import Bar, LiveBars, live_from_ticks
from market_data.tick import SIDES, Tick
from shared import clock, market_calendar

log = logging.getLogger(__name__)

LOAD_CODES = 100  # 켤 때 한 번에 읽는 종목 수


class Trade(NamedTuple):
    """화면에 보내는 틱 한 줄. 칸의 순서가 화면 명세와 같다."""

    code: str
    t: int
    price: int
    volume: int
    cum_volume: int
    side: str
    exchange: str


class StockDay:
    """한 종목의 하루."""

    __slots__ = ("code", "bars", "covered", "recent", "received", "by_price", "by_minute", "value", "ticks", "first_t", "last_t", "price", "version")

    def __init__(self, code: str, prev_close: int | None = None) -> None:
        self.code = code
        self.bars = LiveBars(prev_close)
        self.covered = Coverage()
        self.recent: deque[Trade] = deque()  # 누적 거래량 순서
        self.received: deque[float] = deque()  # recent와 같은 자리. 언제 받았는지
        self.by_price: dict[int, list[int]] = {}  # 가격마다 [모름, 매수, 매도] 수량
        self.by_minute: dict[int, list[int]] = {}
        self.value = 0  # 거래대금(원). 1분봉의 합이다
        self.ticks = 0
        self.first_t: int | None = None
        self.last_t: int | None = None
        self.price: int | None = None
        self.version = 0  # 바뀔 때마다 는다. 만들어 둔 답을 다시 쓸지 가린다

    @property
    def cum_volume(self) -> int:
        return self.covered.last

    @property
    def prev_close(self) -> int | None:
        return self.bars.prev_close

    def add(self, tick: Tick, received: float) -> tuple[Trade, bool, tuple[int, ...]] | None:
        """(틱, 맨 뒤에 붙었는지, 값이 바뀐 봉들). 이미 온 체결이면 None."""
        newest = tick.cum_volume > self.covered.last
        if not self.covered.add(tick.cum_volume, tick.volume):
            return None
        if self.bars.prev_close is None and tick.change is not None:
            self.bars.prev_close = tick.price - tick.change
        start = tick.ts - tick.ts % 60
        before = self.bars.bar(start).traded_value if start in self.bars else 0
        changed = self.bars.add(tick.ts, tick.price, tick.volume, tick.cum_volume)
        if len(changed) == 1:
            self.value += self.bars.bar(start).traded_value - before
        else:
            self.value = sum(self.bars.bar(each).traded_value for each in self.bars.starts)

        side = 1 if tick.side == "buy" else 2 if tick.side == "sell" else 0
        self.by_price.setdefault(tick.price, [0, 0, 0])[side] += tick.volume
        self.by_minute.setdefault(start, [0, 0, 0])[side] += tick.volume
        self.ticks += 1
        self.version += 1
        trade = Trade(tick.symbol, tick.ts, tick.price, tick.volume, tick.cum_volume, tick.side, tick.venue)
        if newest:
            self.price, self.last_t = tick.price, tick.ts
            if self.first_t is None:
                self.first_t = tick.ts
            self.recent.append(trade)
            self.received.append(received)
        else:
            self._insert(trade, received)
        return trade, newest, changed

    def _insert(self, trade: Trade, received: float) -> None:
        at = bisect_right(self.recent, trade.cum_volume, key=lambda each: each.cum_volume)
        if at:  # 가장 오래된 것보다도 앞이면 최근 틱이 아니다
            self.recent.insert(at, trade)
            self.received.insert(at, received)

    def forget_old(self, keep: int, older_than: float) -> None:
        """최근 keep건과, 아직 DB에 없을 수 있는 것만 남긴다."""
        while len(self.recent) > keep and self.received[0] < older_than:
            self.recent.popleft()
            self.received.popleft()

    def last_trades(self, count: int) -> list[Trade]:
        size = len(self.recent)
        return [self.recent[i] for i in range(max(0, size - count), size)]

    def has_gap(self, start: int) -> bool:
        """그 1분에 빠진 체결이 있는지. 앞뒤 분과의 사이가 비었으면 빠진 것이 어느 분의 것인지 몰라서 있다고 본다."""
        bar = self.bars.bar(start)
        return self.covered.is_broken(bar.cum_volume - bar.volume, bar.cum_volume)

    def bar_rows(self) -> np.ndarray:
        """지금까지의 1분봉. 마지막 줄은 만들어지는 봉일 수 있다."""
        rows = np.zeros(len(self.bars), STOCK_BAR)
        for i, start in enumerate(self.bars.starts):
            rows[i] = as_row(self.bars.bar(start))
        return rows

    def price_at(self, seconds: float) -> int | None:
        """그때까지 끝난 마지막 봉의 종가."""
        at = bisect_right(self.bars.starts, seconds - 60)
        return self.bars.bar(self.bars.starts[at - 1]).close if at else None


def as_row(bar: Bar) -> tuple[int, ...]:
    return (bar.bar_close_time, bar.open, bar.high, bar.low, bar.close, bar.volume, bar.traded_value, bar.session, bar.prev_close, bar.cum_volume)


def stock_from_ticks(code: str, ticks: np.ndarray, prev_close: int | None, keep: int) -> StockDay:
    """저장된 하루치 체결로 한 번에 만든다. ticks는 누적 거래량 순서다."""
    stock = StockDay(code, prev_close)
    _, unique = np.unique(ticks["cum_volume"], return_index=True)
    ticks = ticks[unique]
    if not len(ticks):
        return stock
    ts, volume = ticks["t"].astype("i8"), ticks["volume"].astype("i8")
    stock.bars = live_from_ticks(ts, ticks["price"], ticks["volume"], ticks["cum_volume"], prev_close)
    stock.covered = Coverage.of(ticks["cum_volume"], ticks["volume"])
    stock.value = sum(stock.bars.bar(start).traded_value for start in stock.bars.starts)
    stock.by_price = _by_side(ticks["price"].astype("i8"), ticks["side"], volume)
    stock.by_minute = _by_side(ts // 60 * 60, ticks["side"], volume)
    stock.ticks, stock.first_t, stock.last_t, stock.price = len(ticks), int(ts[0]), int(ts[-1]), int(ticks["price"][-1])
    for t, price, amount, cum, side, nxt in ticks[-keep:].tolist():
        stock.recent.append(Trade(code, t, price, amount, cum, SIDES[side], "NXT" if nxt else "KRX"))
        stock.received.append(0.0)
    return stock


def _by_side(keys: np.ndarray, side: np.ndarray, volume: np.ndarray) -> dict[int, list[int]]:
    found, position = np.unique(keys, return_inverse=True)
    table = np.zeros((len(found), 3), dtype=np.int64)
    np.add.at(table, (position, side), volume)
    return dict(zip(found.tolist(), table.tolist(), strict=True))


class LiveMarket:
    def __init__(self, config: Config, history: History, pool: ThreadPoolExecutor) -> None:
        self.config = config
        self.history = history
        self.pool = pool  # DB를 읽는 스레드
        self.day = history.day
        self.stocks: dict[str, StockDay] = {}
        self.last_tick_t: int | None = None
        self.last_received = 0.0  # 가장 최근에 큐로 온 체결을 수집기가 받은 때
        self.catching_up = False
        self.positions = {config.trade_stream: "$", config.fill_stream: "$"}
        # 새 일을 듣는 쪽(Hub). 화면을 모르는 채로 시험할 수 있게 함수로 받는다
        self.on_trade: Callable[[StockDay, Trade, bool, tuple[int, ...]], None] = lambda *_: None
        self.on_new_day: Callable[[], None] = lambda: None
        self.on_caught_up: Callable[[], None] = lambda: None

    # --- 켤 때 ---

    async def load(self) -> None:
        """그날 체결을 DB에서 읽어 메모리를 채우고, 큐를 어디부터 읽을지 정한다."""
        loop = asyncio.get_running_loop()
        stocks, last_received = await loop.run_in_executor(self.pool, self._load, self.day)
        self.stocks = stocks
        self.last_tick_t = max((stock.last_t for stock in stocks.values() if stock.last_t), default=None)
        start = clock.day_start(self.day) if last_received is None else last_received - self.config.restart_overlap_seconds
        self.positions = {self.config.trade_stream: tick_queue.id_at(start), self.config.fill_stream: tick_queue.id_at(start)}
        log.info("loaded %s: %d stocks, %d ticks", self.day, len(stocks), sum(stock.ticks for stock in stocks.values()))

    def _load(self, day: date) -> tuple[dict[str, StockDay], float | None]:
        last_received = self.history.last_received(day)  # 체결보다 먼저 읽는다. 읽는 사이에 저장된 것이 빠지지 않게 한다
        closes = self.history.previous_closes(day)
        codes = sorted(set(self.history.companies()) | set(closes))
        stocks = {code: StockDay(code, closes.get(code)) for code in codes}
        for i in range(0, len(codes), LOAD_CODES):
            for code, ticks in self.history.day_ticks(codes[i : i + LOAD_CODES], day).items():
                stocks[code] = stock_from_ticks(code, ticks, closes.get(code), self.config.recent_ticks)
        return stocks, last_received

    # --- 큐를 읽는 동안 ---

    async def run(self) -> None:
        """큐를 이어 읽는다. Redis가 멈추면 다시 붙을 때까지 기다렸다가 멈춘 곳부터 읽는다."""
        client = tick_queue.connect(self.config)
        failed = False
        try:
            while True:
                try:
                    found = await tick_queue.read(client, self.positions, self.config.read_count, block=0.2)
                except tick_queue.UNAVAILABLE as error:
                    if not failed:
                        log.warning("queue is not available: %s", type(error).__name__)
                    failed = True
                    await asyncio.sleep(0.5)
                    continue
                if failed:
                    failed = False
                    log.info("queue is available again")
                await self._start_day_if_changed(market_calendar.latest_trading_day(clock.now()))
                await self._take(found)
        finally:
            await client.aclose()

    async def _take(self, found: dict[str, list[tick_queue.Message]]) -> None:
        now = clock.now()
        for message in found.get(self.config.trade_stream, []):
            self.positions[self.config.trade_stream] = message.id
            tick = _read_trade(message)
            if tick is not None:
                await self._start_day_if_changed(clock.to_kst(tick.ts).date())
                self.last_received = tick.recv_ts / 1e6
                self._apply(tick, now)
        for message in found.get(self.config.fill_stream, []):
            self.positions[self.config.fill_stream] = message.id
            tick = _read_filled(message)
            if tick is not None:
                self._apply(tick, now)
        self._watch_delay(found.get(self.config.trade_stream, []), now)
        if found:
            self._forget_old(now)

    def _apply(self, tick: Tick, now: float) -> None:
        begin = clock.day_start(self.day)
        if not tick.has_place or not begin <= tick.ts < begin + intervals.DAY:
            return
        stock = self.stocks.get(tick.symbol)
        if stock is None:
            stock = self.stocks[tick.symbol] = StockDay(tick.symbol)
        result = stock.add(tick, now)
        if result is None:
            return
        trade, newest, changed = result
        if self.last_tick_t is None or trade.t > self.last_tick_t:
            self.last_tick_t = trade.t
        self.on_trade(stock, trade, newest, changed)

    def _watch_delay(self, taken: list[tick_queue.Message], now: float) -> None:
        """10초 넘게 밀리면 봉만 계산하며 따라잡고, 다 따라잡으면 화면에 최근 체결을 새로 보낸다."""
        behind = now - tick_queue.seconds_of(taken[-1].id) if taken else 0.0
        if not self.catching_up and behind > self.config.catch_up_seconds:
            self.catching_up = True
            log.warning("%.0f seconds behind the queue. sending snapshots after catching up", behind)
        elif self.catching_up and behind < 1.0:
            self.catching_up = False
            log.info("caught up with the queue")
            self.on_caught_up()

    def _forget_old(self, now: float) -> None:
        for stock in self.stocks.values():
            if len(stock.recent) > self.config.recent_ticks:
                stock.forget_old(self.config.recent_ticks, now - self.config.recent_seconds)

    async def _start_day_if_changed(self, day: date) -> None:
        """거래일이 바뀌면 메모리를 비운다. 08:00이 되거나, 시계가 조금 늦어 그보다 먼저 새 날의 체결이 오면 바뀐다."""
        if day <= self.day or not market_calendar.is_trading_day(day):
            return
        if clock.now() < clock.at(day, market_calendar.OPEN_HOUR) - 5:  # 날짜가 이상한 체결에 오늘을 지우지 않는다
            return
        log.info("new trading day %s", day)
        self.day = day
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(self.pool, self.history.refresh, day)
            self.stocks, _ = await loop.run_in_executor(self.pool, self._load, day)
        except (ClickHouseError, OSError) as error:  # 전일 종가는 첫 체결의 전일 대비로 안다
            log.error("cannot read ClickHouse: %s. starting %s with the queue only", type(error).__name__, day)
            self.stocks = {code: StockDay(code) for code in self.stocks}
        self.last_tick_t = max((stock.last_t for stock in self.stocks.values() if stock.last_t), default=None)
        self.on_new_day()


def _read_trade(message: tick_queue.Message) -> Tick | None:
    try:
        return tick_queue.from_fields(message.fields)
    except ValueError as error:  # 하나가 이상해도 나머지는 읽는다
        log.error("cannot read trade %s: %s", message.id, error)
        return None


def _read_filled(message: tick_queue.Message) -> Tick | None:
    try:
        return tick_queue.read_fill(message.fields).tick
    except ValueError as error:
        log.error("cannot read fill %s: %s", message.id, error)
        return None
