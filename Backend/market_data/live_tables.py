"""큐를 거치지 않는 호가와 지수를 DB에서 읽어 메모리에 둔다.

호가는 체결보다 많아서 큐로 옮기기 전까지 DB를 거친다(명세 "새 구조"). 누가 보는 종목만 읽는다.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

import numpy as np
from clickhouse_connect.driver.exceptions import ClickHouseError

from market_data.config import Config
from market_data.history import INDEX_CODES, History
from shared import clock, market_calendar

log = logging.getLogger(__name__)

LOOK_BACK = 10.0  # 한 번 읽은 종목은 이만큼 앞부터만 다시 읽는다. 저장이 이보다 늦어지는 일은 드물다
RECENT_SECONDS = 60.0  # 한 종목의 호가를 물으면 이만큼 앞부터 먼저 찾는다. 거래가 많은 종목은 하루 호가가 수십만 줄이다
CLOSED_POLL_SECONDS = 5.0  # 장이 닫혀 있으면 새 호가가 없다
TROUBLE_SECONDS = 2.0  # DB가 답하지 않으면 이만큼 쉬고 다시 읽는다


class IndexDay:
    """한 지수의 하루. values는 (t, 값)이고 오래된 것부터다."""

    def __init__(self, name: str, day: date) -> None:
        self.name = name
        self.day = day
        self.values: list[tuple[int, float]] = []
        self.change = 0.0

    def add(self, rows: np.ndarray) -> bool:
        """새 값만 더한다. 더한 것이 있으면 참."""
        last = self.values[-1][0] if self.values else 0
        fresh = [(t, price, change) for t, price, change in rows.tolist() if t > last]
        self.values += [(t, price) for t, price, _ in fresh]
        if fresh:
            self.change = fresh[-1][2]
        return bool(fresh)

    @property
    def value(self) -> float:
        return self.values[-1][1]

    @property
    def t(self) -> int:
        return self.values[-1][0]

    def as_rows(self) -> np.ndarray:
        """History.index_day와 같은 모양."""
        rows = np.zeros(len(self.values), np.dtype([("t", "<u4"), ("price", "<f8"), ("change", "<f8")]))
        if self.values:
            rows["t"], rows["price"] = zip(*self.values, strict=True)
            rows["change"] = self.change - (self.value - rows["price"])
        return rows


class LiveTables:
    def __init__(self, config: Config, pool: ThreadPoolExecutor) -> None:
        self.config = config
        self.pool = pool
        self.reader: History | None = None  # 지난 봉을 읽는 연결과 따로 쓴다. 큰 물음에 막히지 않게 한다
        self.books: dict[str, tuple[Any, ...]] = {}
        self.indices: dict[str, IndexDay] = {}
        self.watched: Callable[[], Iterable[str]] = lambda: ()  # 지금 누가 호가를 보고 있는 종목
        self.on_books: Callable[[], None] = lambda: None
        self.on_indices: Callable[[], None] = lambda: None

    async def load(self) -> None:
        loop = asyncio.get_running_loop()
        self.reader = await loop.run_in_executor(self.pool, History, self.config)
        await loop.run_in_executor(self.pool, self._load_indices, clock.today())

    def _load_indices(self, today: date) -> None:
        assert self.reader is not None
        day = self.reader.last_index_day(today)
        if day is None:
            return
        for name in INDEX_CODES:
            index = IndexDay(name, day)
            if index.add(self.reader.index_day(name, day)):
                self.indices[name] = index

    async def read_book(self, code: str, moment: float) -> tuple[Any, ...] | None:
        """그날 moment까지의 마지막 호가."""
        assert self.reader is not None
        begin = clock.day_start(clock.to_kst(moment).date())
        for since in (max(begin, moment - RECENT_SECONDS), begin):
            found = await asyncio.get_running_loop().run_in_executor(self.pool, self.reader.books, [code], since, moment)
            if found:
                return found[0]
        return None

    # --- 계속 읽기 ---

    async def run_books(self) -> None:
        """누가 보는 종목의 호가를 0.2초마다 읽는다."""
        assert self.reader is not None
        loop = asyncio.get_running_loop()
        last_read: dict[str, float] = {}
        while True:
            started = loop.time()
            codes = set(self.watched())
            self.books = {code: book for code, book in self.books.items() if code in codes}
            fresh = codes - last_read.keys()
            is_open = market_calendar.session_at(clock.now()) != "closed"
            due = [code for code in codes if code not in fresh and (is_open or started - last_read[code] > CLOSED_POLL_SECONDS)]
            try:
                now = clock.now()
                if due:
                    self._keep(await loop.run_in_executor(self.pool, self.reader.books, due, now - LOOK_BACK, now))
                if fresh:  # 처음 보는 종목은 그날 처음부터 찾는다
                    begin = clock.day_start(market_calendar.latest_trading_day(now))
                    self._keep(await loop.run_in_executor(self.pool, self.reader.books, sorted(fresh), begin, now))
                last_read = {code: started if code in fresh or code in due else last_read[code] for code in codes}
            except (ClickHouseError, OSError) as error:
                log.warning("cannot read orderbooks: %s", type(error).__name__)
                await asyncio.sleep(TROUBLE_SECONDS)
            if codes:
                self.on_books()
            await asyncio.sleep(max(0.02, self.config.book_poll_seconds - (loop.time() - started)))

    def _keep(self, rows: list[tuple[Any, ...]]) -> None:
        for row in rows:
            known = self.books.get(row[0])
            if known is None or row[1] >= known[1]:
                self.books[row[0]] = row

    async def run_indices(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(self.config.index_poll_seconds)
            try:
                if await loop.run_in_executor(self.pool, self._read_indices, clock.today()):
                    self.on_indices()
            except (ClickHouseError, OSError) as error:
                log.warning("cannot read indices: %s", type(error).__name__)
                await asyncio.sleep(TROUBLE_SECONDS)

    def _read_indices(self, today: date) -> bool:
        """새 값이 있으면 참. 새 날의 첫 값이 오면 그날로 갈아 끼운다."""
        assert self.reader is not None
        changed = False
        for name in INDEX_CODES:
            index = self.indices.get(name)
            since = index.t if index and index.day == today else clock.day_start(today)
            rows = self.reader.index_since(name, since)
            if index is None or index.day != today:
                index = IndexDay(name, today)
            if index.add(rows):
                self.indices[name] = index
                changed = True
        return changed
