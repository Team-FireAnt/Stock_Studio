"""큐의 체결을 ClickHouse에 저장한다(명세 2번): `python -m market_data.db_writer`

`db-writer`라는 이름으로 읽고, 저장이 끝난 뒤에 "읽었다"고 표시한다. 그래서 언제 꺼도 잃지 않는다.
저장은 됐는데 표시를 못 하고 꺼지면 같은 것이 다시 오므로, DB에 있는 것은 누적 거래량으로 거른다.
"""

from __future__ import annotations

import asyncio
import fcntl
import logging
import signal
import time
from typing import IO

from clickhouse_connect.driver.exceptions import ClickHouseError
from redis.exceptions import ResponseError

from market_data import config as configuration
from market_data import tick_queue
from market_data.config import Config
from market_data.metrics import REPORT_SECONDS, Usage
from market_data.tick import Tick
from market_data.trade_store import TradeStore
from shared import clock

log = logging.getLogger(__name__)

GROUP = "db-writer"
CONSUMER = "writer"  # 하나만 켜므로 이름도 하나다. 다시 켜도 앞에서 받아 둔 것을 이어받는다
MAX_WAIT_SECONDS = 30.0
ALERT_AGAIN_SECONDS = 60.0


class DbWriter:
    def __init__(self, config: Config) -> None:
        if config.trade_store != "queue":
            raise SystemExit("refused: MARKET_TRADE_STORE is not 'queue', so the collector already stores trades")
        self.config = config
        self.client = tick_queue.connect(config)
        self.store: TradeStore | None = None
        self.stop = asyncio.Event()
        self.behind = 0.0  # 저장하지 못한 가장 오래된 체결이 큐에 들어온 지 몇 초
        self._streams = (config.trade_stream, config.fill_stream)
        self._waiting: dict[str, list[tick_queue.Message]] = {stream: [] for stream in self._streams}
        self._alerted = 0.0

    async def run(self) -> None:
        """켜면 먼저 앞에서 받고 표시하지 못한 것부터 저장한다."""
        positions = {stream: "0" for stream in self._streams}  # "0"은 받아 두고 표시하지 않은 것, ">"는 새것이다
        next_store = time.monotonic()
        while not self.stop.is_set():
            try:
                found = await self._read(positions, max(0.0, next_store - time.monotonic()))
            except tick_queue.UNAVAILABLE as error:
                log.warning("queue is not available: %s", type(error).__name__)
                await asyncio.sleep(1)
                continue
            for stream in self._streams:
                messages = found.get(stream, [])
                self._waiting[stream] += messages
                if positions[stream] != ">":
                    positions[stream] = messages[-1].id if messages else ">"
            if time.monotonic() >= next_store or sum(map(len, self._waiting.values())) >= self.config.store_memory:
                await self._save()
                next_store = max(next_store + self.config.store_seconds, time.monotonic())
        await self._save(once=True)
        await self.client.aclose()

    async def _read(self, positions: dict[str, str], block: float) -> dict[str, list[tick_queue.Message]]:
        try:
            answer = await self.client.xreadgroup(GROUP, CONSUMER, positions, count=self.config.read_count, block=max(1, int(block * 1000)))
            return tick_queue.parse(answer, keep_deleted=True)
        except ResponseError as error:
            if "NOGROUP" not in str(error):
                raise
            for stream in self._streams:  # 처음 켰거나 큐가 비워졌다
                await tick_queue.ensure_group(self.client, stream, GROUP)
            self.store = None  # 시험 날을 다시 시작하면 DB도 비운다. 무엇이 저장됐는지 새로 읽는다
            return {}

    async def _save(self, once: bool = False) -> None:
        """모은 것을 넣고 표시한다. DB가 받지 못하면 넣을 때까지 간격을 늘리며 다시 한다. 그동안 큐가 기다려 준다."""
        waiting, failures = self._waiting, 0
        if not any(waiting.values()):
            self.behind = 0.0
            return
        ticks = [tick for message in waiting[self.config.trade_stream] if (tick := _read_trade(message))]
        fills = [fill for message in waiting[self.config.fill_stream] if (fill := _read_fill(message))]
        while True:
            self._watch_delay()
            try:
                await asyncio.to_thread(self._store, ticks, fills)
                break
            except (ClickHouseError, OSError) as error:
                failures += 1
                log.warning("cannot store %d trades: %s", len(ticks), type(error).__name__)
                if once or self.stop.is_set():
                    return
                await asyncio.sleep(min(2.0**failures, MAX_WAIT_SECONDS))
        await self._acknowledge()

    def _store(self, ticks: list[Tick], fills: list[tick_queue.Fill]) -> None:
        if self.store is None:
            self.store = TradeStore(self.config)
        self.store.store(ticks, fills)

    async def _acknowledge(self) -> None:
        """표시를 못 해도 저장은 끝났다. 다시 오면 누적 거래량으로 거른다."""
        waiting, self._waiting = self._waiting, {stream: [] for stream in self._streams}
        try:
            async with self.client.pipeline(transaction=False) as pipeline:
                for stream, messages in waiting.items():
                    if messages:
                        pipeline.xack(stream, GROUP, *(message.id for message in messages))
                await pipeline.execute()
        except (*tick_queue.UNAVAILABLE, ResponseError) as error:
            log.warning("stored but cannot acknowledge: %s", type(error).__name__)

    def _watch_delay(self) -> None:
        """5분 넘게 밀리면 알린다. 2시간이 지나면 큐에서 지워져 잃기 때문이다."""
        oldest = min(tick_queue.seconds_of(messages[0].id) for messages in self._waiting.values() if messages)
        self.behind = clock.now() - oldest
        if self.behind > self.config.store_alert_seconds and time.monotonic() - self._alerted > ALERT_AGAIN_SECONDS:
            self._alerted = time.monotonic()
            log.error("ALERT storing trades is %.0f minutes behind. the queue keeps them for %.0f minutes", self.behind / 60, self.config.queue_keep_seconds / 60)


def _read_trade(message: tick_queue.Message) -> Tick | None:
    if not message.fields:  # 받아 두기만 하고 2시간 넘게 꺼져 있었다. 저녁 채우기가 다시 찾는다
        log.error("trade %s was removed from the queue before it was stored", message.id)
        return None
    try:
        return tick_queue.from_fields(message.fields)
    except ValueError as error:
        log.error("cannot read trade %s: %s", message.id, error)
        return None


def _read_fill(message: tick_queue.Message) -> tick_queue.Fill | None:
    if not message.fields:
        return None
    try:
        return tick_queue.read_fill(message.fields)
    except ValueError as error:
        log.error("cannot read fill %s: %s", message.id, error)
        return None


def lock(config: Config) -> IO[str]:
    """저장 프로그램은 하나만 켠다. 프로그램이 죽으면 잠금은 저절로 풀린다."""
    path = config.var / f"db_writer.{config.clickhouse_db}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    file = path.open("w", encoding="utf-8")
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit("refused: another db_writer is already running") from None
    return file


async def run(config: Config) -> None:
    writer = DbWriter(config)
    loop = asyncio.get_running_loop()
    for name in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(name, writer.stop.set)
    reporting = asyncio.create_task(_report(writer))
    await writer.run()
    reporting.cancel()


async def _report(writer: DbWriter) -> None:
    before, usage = 0, Usage()
    while True:
        await asyncio.sleep(REPORT_SECONDS)
        stored = writer.store.stored if writer.store else 0
        log.info("last minute: %d trades stored, %.1f seconds behind, cpu %.0f%%, memory %.0fMB", stored - before, writer.behind, *usage.read())
        before = stored


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    config = configuration.load()
    held = lock(config)
    log.info("storing trades from the queue into %s", config.clickhouse_db)
    asyncio.run(run(config))
    held.close()


if __name__ == "__main__":
    main()
