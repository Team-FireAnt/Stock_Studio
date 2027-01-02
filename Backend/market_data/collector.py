"""수집기: LS증권의 실시간 시세를 받아 큐와 ClickHouse에 넣는다. `python -m market_data.collector`

체결은 큐로, 호가와 VI와 지수와 LS 뉴스 제목은 지금처럼 바로 ClickHouse로 간다. 빠진 체결을 찾아 채우는 일도 여기서 한다.
LS의 토큰을 함께 써야 해서다. 받는 일이 늘 먼저이고, 나머지가 막혀도 받는 일은 멈추지 않는다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal
import time
from collections import deque
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path

import httpx
from clickhouse_connect.driver.exceptions import ClickHouseError
from redis.exceptions import ResponseError

from market_data import config as configuration
from market_data import db, graph_outbox, ls, tick_queue, trade_store
from market_data.config import Config
from market_data.db_writer import GROUP
from market_data.gaps import Filler, Gap, GapFinder
from market_data.halts import HaltWatcher
from market_data.metrics import REPORT_SECONDS, Usage
from market_data.queue_sender import QueueSender
from market_data.tables import TABLES, TableWriter
from market_data.tick import Tick
from shared import clock, market_calendar

log = logging.getLogger(__name__)

DELAY_TICKS = 50  # 늦어진 시간을 재는 최근 체결 수
RESTORE_SECONDS = 600.0  # 다시 켰을 때 큐에서 거슬러 읽는 시간
SCAN_CHUNK = 100
EVENING_DONE = "evening_fill"  # market_state의 이름. 1분봉 저장이 이것을 기다린다


class DirectStore:
    """MARKET_TRADE_STORE=collector일 때 체결을 큐와 따로 바로 저장한다(명세 "옮기는 순서" 2번). 이때는 db_writer를 켜지 않는다."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.ticks: deque[Tick] = deque()
        self.fills: deque[tick_queue.Fill] = deque()
        self._store: trade_store.TradeStore | None = None
        self._batch: tuple[list[Tick], list[tick_queue.Fill]] = ([], [])

    async def run(self) -> None:
        failures = 0
        while True:
            await asyncio.sleep(self.config.store_seconds if not failures else min(2.0**failures, 30.0))
            try:
                await asyncio.to_thread(self.flush)
                failures = 0
            except (ClickHouseError, OSError) as error:
                failures += 1
                log.warning("cannot store trades (%d waiting): %s", len(self.ticks), type(error).__name__)

    def flush(self) -> None:
        if self._store is None:
            self._store = trade_store.TradeStore(self.config)
        if not any(self._batch):
            self._batch = [self.ticks.popleft() for _ in range(len(self.ticks))], [self.fills.popleft() for _ in range(len(self.fills))]
        self._store.store(*self._batch)
        self._batch = ([], [])


class Collector:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.sender = QueueSender(config)
        self.tables = {table: TableWriter(config, table) for table in TABLES}
        self.direct = DirectStore(config) if config.trade_store == "collector" else None
        self.finder = GapFinder(config.gap_wait_seconds)
        self.apis = [ls.Api(config, key) for key in ls.read_keys(config)]
        self.filler = Filler(config, self.apis, self._publish, lambda: self.delay > config.fill_pause_lag_seconds)
        self.halts = HaltWatcher(config, self.apis[0], self.take)
        self.sessions: list[ls.Session] = []
        self.received = 0
        self._delays: deque[float] = deque(maxlen=DELAY_TICKS)
        self._last_received = 0.0

    # --- 받은 것 나누기 ---

    def _hand_to_graph(self, found: ls.Row) -> None:
        """뉴스 제목은 그래프 DB에도 따로 간다. 하루 수천 건뿐이라 여기서 바로 적는다."""
        names = [name for name, _ in TABLES[found.table]]
        row = dict(zip(names, found.values, strict=True)) | {"raw": ""}
        row["ts"], row["recv_ts"] = row["ts"] / 1e3, row["recv_ts"] / 1e6
        graph_outbox.drop(self.config.var / "graph-outbox", found.table, names, [list(row.values())])

    def take(self, found: Tick | ls.Row) -> None:
        """받은 것마다 바로 불린다. 여기서 기다리는 일은 하지 않는다."""
        if isinstance(found, ls.Row):
            self.tables[found.table].put(found.values)
            if found.table == "ls_news":
                self._hand_to_graph(found)
            return
        self.sender.put(found)
        if self.direct:
            self.direct.ticks.append(found)
        self.received += 1
        self._last_received = time.monotonic()
        self._delays.append(found.recv_ts / 1e6 - found.ts)
        if not self.finder.see(found, self._last_received):
            self.filler.see_late(found)

    def _publish(self, messages: Sequence[Mapping[str, str | int]]) -> None:
        self.sender.put_fill(messages)
        if self.direct:
            fields = ([part for name, value in message.items() for part in (name.encode(), str(value).encode())] for message in messages)
            self.direct.fills.extend(tick_queue.read_fill(each) for each in fields)

    @property
    def delay(self) -> float:
        """받는 일이 늦어진 시간(초). 체결 시각이 초까지만 있어, 최근 체결 가운데 가장 짧은 것으로 본다. 조용하면 0이다."""
        if not self._delays or time.monotonic() - self._last_received > 5:
            return 0.0
        return min(self._delays)

    # --- 켜고 끄기 ---

    async def run(self, stop: asyncio.Event) -> None:
        plan = await self._plan()
        await self._restore()
        pace = ls.Pace(self.config.registrations_per_second)
        for api in self.apis:
            for i, wanted in enumerate(plan[api.key.name]):
                self.sessions.append(ls.Session(self.config, api, f"{api.key.name}#{i + 1}", wanted, pace, self.take))
        works = [session.run() for session in self.sessions]
        works += [self.sender.run(), self._find_gaps(), self._report(), self.halts.run()]
        works += [table.run() for table in self.tables.values()]
        if self.direct:
            works.append(self.direct.run())
        if self.config.fill == "on":
            works += [self.filler.run(), self._fill_stored_holes(), self._evenings()]
        tasks = [asyncio.create_task(work, name=work.__qualname__) for work in works]
        stopping = asyncio.create_task(stop.wait())
        done, _ = await asyncio.wait([stopping, *tasks], return_when=asyncio.FIRST_COMPLETED)
        broken = [task for task in done if task is not stopping]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self._close()
        for task in broken:  # 뒤에서 도는 일은 끝나지 않는다. 끝났으면 잘못된 것이라 알리고 꺼진다
            task.result()

    async def _close(self) -> None:
        await self.sender.close()
        await asyncio.gather(*(table.close() for table in self.tables.values()))
        if self.direct:
            await asyncio.to_thread(self.direct.flush)
        for api in self.apis:
            await api.close()

    async def _plan(self) -> dict[str, list[list[ls.Registration]]]:
        """어느 키가 어느 종목을 맡는지. 배정 파일이 있으면 그대로 쓰고, 없으면 만들어 다음에도 똑같이 쓴다."""
        names = [api.key.name for api in self.apis]
        path = Path(self.config.allocation_file) if self.config.allocation_file else None
        if path and path.exists():
            codes = {name: list(found) for name, found in json.loads(path.read_text(encoding="utf-8")).items()}
            if unknown := sorted(set(codes) - set(names)):
                raise SystemExit(f"{path.name} names keys that are not in LS_KEYS: {', '.join(unknown)}")
            plan = {name: ls.allocate(codes.get(name, []), [name], self.config)[name] for name in names}
        else:
            stocks = [stock.code for stock in await self._stocks()]
            plan = ls.allocate(stocks, names, self.config)
            if path:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({name: stocks[i :: len(names)] for i, name in enumerate(names)}), encoding="utf-8")
        if not ls.add_others(plan, self.config):
            log.warning("no session has room for VI, market state, indices or news")
        count = sum(each.tr_code == ls.TRADE for sessions in plan.values() for session in sessions for each in session)
        log.info("%d stocks over %d keys and %d sessions", count, len(names), sum(map(len, plan.values())))
        return plan

    async def _stocks(self) -> list[ls.Stock]:
        failures = 0
        while True:
            try:
                return await self.apis[0].stocks()
            except (httpx.HTTPError, ls.LsError, OSError) as error:
                failures += 1
                log.warning("cannot read the stock list: %s", type(error).__name__)
                await asyncio.sleep(min(2.0**failures, 30.0))

    async def _restore(self) -> None:
        """꺼지기 전의 마지막 체결을 되살린다. 그래야 꺼져 있던 동안이 빠진 곳으로 잡혀 LS에서 다시 받는다."""
        today = clock.today()
        last: dict[str, Tick] = {}
        try:
            last = await asyncio.to_thread(lambda: trade_store.last_ticks(db.connect(self.config), today))
        except (ClickHouseError, OSError) as error:
            log.warning("cannot read stored trades: %s", type(error).__name__)
        stored_until = max((tick.recv_ts for tick in last.values()), default=0) / 1e6
        position = tick_queue.id_at(max(clock.day_start(today), stored_until - 10, clock.now() - RESTORE_SECONDS))
        try:
            while found := (await tick_queue.read(self.sender.client, {self.config.trade_stream: position}, self.config.read_count, block=0.001)).get(self.config.trade_stream):
                position = found[-1].id
                for tick in map(tick_queue.from_fields, (message.fields for message in found)):
                    if clock.to_kst(tick.ts).date() == today and (tick.symbol not in last or tick.cum_volume > last[tick.symbol].cum_volume):
                        last[tick.symbol] = tick
        except (*tick_queue.UNAVAILABLE, ValueError) as error:
            log.warning("cannot read the queue: %s", type(error).__name__)
        self.finder.last = last
        if last:
            log.info("restored the last trade of %d stocks", len(last))

    # --- 빠진 체결 ---

    async def _find_gaps(self) -> None:
        while True:
            await asyncio.sleep(0.1)
            for gap in self.finder.confirm(time.monotonic()):
                if self.config.fill == "on":
                    self.filler.add(gap)
                else:
                    self._publish([gap.message(), {"kind": "done", "gap_id": gap.id, "state": "later"}])

    async def _fill_stored_holes(self) -> None:
        """앞에 켰을 때 찾고도 못 채운 곳을 이어서 채운다."""
        if not market_calendar.is_trading_day(clock.today()):
            return await asyncio.Event().wait()
        try:
            for before, after in await asyncio.to_thread(self._scan, clock.today()):
                self.filler.add(Gap(before, after))
        except (ClickHouseError, OSError) as error:
            log.warning("cannot look for holes in stored trades: %s", type(error).__name__)
        await asyncio.Event().wait()

    def _scan(self, day: date) -> list[tuple[Tick | None, Tick]]:
        client = db.connect(self.config)
        symbols = trade_store.day_symbols(client, day)
        return [hole for i in range(0, len(symbols), SCAN_CHUNK) for hole in trade_store.read_holes(client, day, symbols[i : i + SCAN_CHUNK])]

    async def _evenings(self) -> None:
        """거래일 저녁마다 한 번, 장중에 못 채운 것을 마지막으로 확인한다."""
        done: date | None = None
        while True:
            today, now = clock.today(), clock.now()
            start, end = (moment_of(today, text) for text in (self.config.evening_at, self.config.evening_until))
            if market_calendar.is_trading_day(today) and start <= now < end and done != today:
                try:
                    await self.fill_evening(today, end)
                    done = today
                except (ClickHouseError, OSError) as error:
                    log.warning("evening filling failed and will start again: %s", type(error).__name__)
            await asyncio.sleep(5)

    async def fill_evening(self, day: date, deadline: float) -> None:
        await self._wait_until_stored(deadline)
        holes = await asyncio.to_thread(self._scan, day)
        log.info("evening: %d holes to fill", len(holes))
        results = await self.filler.run_evening(holes, deadline)
        await self._wait_until_stored(deadline)
        value = json.dumps({"filled": results["filled"], "later": results["later"], "t": int(clock.now())})
        await asyncio.to_thread(lambda: db.connect(self.config).insert("market_state", [(f"{EVENING_DONE}:{day}", value)], column_names=["name", "value"]))
        log.info("evening: %d holes filled, %d left", results["filled"], results["later"])

    async def _wait_until_stored(self, deadline: float) -> None:
        """받은 것과 채운 것이 모두 DB에 들어갈 때까지 기다린다."""
        while clock.now() < deadline:
            await asyncio.sleep(0.2)
            if self.direct:
                if not self.direct.ticks and not self.direct.fills and not any(self.direct._batch):
                    return
            elif not self.sender.waiting and not self.sender.fills:
                try:
                    if await tick_queue.is_all_read(self.sender.client, (self.config.trade_stream, self.config.fill_stream), GROUP):
                        return
                except (*tick_queue.UNAVAILABLE, ResponseError):
                    pass

    # --- 기록 ---

    async def _report(self) -> None:
        before, usage = 0, Usage()
        while True:
            await asyncio.sleep(REPORT_SECONDS)
            books = self.tables["ticks_orderbook"]
            log.info(
                "last minute: %d trades, %.1fs delay, %d/%d sessions, waiting %d trades %d books, gaps %d open %d filled %d later, cpu %.0f%%, memory %.0fMB",
                self.received - before, self.delay, sum(session.connected for session in self.sessions), len(self.sessions), len(self.sender.waiting), len(books.waiting),
                len(self.filler.gaps), self.filler.results["filled"], self.filler.results["later"], *usage.read(),
            )  # fmt: skip
            before = self.received


def moment_of(day: date, text: str) -> int:
    hour, minute = text.split(":")
    return clock.at(day, int(hour), int(minute))


async def run(config: Config) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for name in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(name, stop.set)
    await Collector(config).run(stop)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(run(configuration.load()))


if __name__ == "__main__":
    main()
