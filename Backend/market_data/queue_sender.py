"""받은 체결을 큐에 넣는다(명세 1번). 0.05초마다 모아 한 번에 보낸다.

Redis가 받지 못하면 메모리에 두고, 20만 건을 넘으면 파일에 적는다. 다시 살아나면 오래된 것부터 보낸다.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Mapping, Sequence
from itertools import islice

from market_data import tick_queue
from market_data.config import Config
from market_data.tick import FIELDS, Tick, from_fields, to_fields
from shared import clock

log = logging.getLogger(__name__)

PIPELINE = 2_000  # 한 번에 보내는 수. Redis가 한 요청에 오래 묶이지 않게 한다
REMEMBER_SECONDS = 5.0  # Redis는 1초마다 디스크에 적는다. 갑자기 꺼지면 잃을 수 있는 것보다 넉넉하게 기억한다
TRIM_SECONDS = 5.0


class QueueSender:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.client = tick_queue.connect(config)
        self.waiting: deque[Tick] = deque()
        self.fills: deque[Mapping[str, str | int]] = deque()
        self.file = config.spool / "trades.tsv"
        self.is_down = False
        self.sent = 0
        self._recent: deque[tuple[str, Tick]] = deque()  # 최근에 넣은 것과 그 번호
        self._file_position = 0
        self._next_trim = 0.0

    def put(self, tick: Tick) -> None:
        self.waiting.append(tick)

    def put_fill(self, messages: Sequence[Mapping[str, str | int]]) -> None:
        self.fills.extend(messages)

    async def run(self) -> None:
        loop = asyncio.get_running_loop()
        next_send = loop.time()
        while True:
            try:
                await self._trim_sometimes()  # 큐가 꽉 차면 지워야 다시 들어간다. 그래서 보내기보다 먼저 한다
                if self.is_down or self.file.exists():
                    await self._recover()
                await self.send()
            except tick_queue.UNAVAILABLE as error:
                if not self.is_down:
                    log.error("queue is not available: %s. keeping trades in memory", type(error).__name__)
                self.is_down = True
                if len(self.waiting) > self.config.memory_ticks:
                    await asyncio.to_thread(self.write_file)
                await asyncio.sleep(0.5)
            next_send = max(next_send + self.config.send_seconds, loop.time())
            await asyncio.sleep(next_send - loop.time())

    async def send(self) -> None:
        """모인 것을 모두 보낸다. 보내다 실패한 것은 그대로 남아 다시 보낸다. 두 번 들어가면 읽는 쪽이 누적 거래량으로 거른다."""
        while self.waiting:
            ticks = list(islice(self.waiting, PIPELINE))
            await self._send_some(ticks)
            for _ in ticks:  # 보내는 사이에 새로 온 것은 남긴다
                self.waiting.popleft()
        while self.fills:
            messages = list(islice(self.fills, PIPELINE))
            await tick_queue.add_fill(self.client, self.config.fill_stream, messages)
            for _ in messages:
                self.fills.popleft()

    async def _send_some(self, ticks: list[Tick]) -> None:
        ids = await tick_queue.add_trades(self.client, self.config.trade_stream, ticks)
        self.sent += len(ticks)
        self._recent.extend((number.decode(), tick) for number, tick in zip(ids, ticks, strict=True))
        oldest = (clock.now() - REMEMBER_SECONDS) * 1_000_000
        while self._recent and self._recent[0][1].recv_ts < oldest:
            self._recent.popleft()

    async def close(self) -> None:
        try:
            async with asyncio.timeout(5):
                if self.is_down or self.file.exists():
                    await self._recover()
                await self.send()
        except (*tick_queue.UNAVAILABLE, TimeoutError):
            self.write_file()
        await self.client.aclose()

    async def _trim_sometimes(self) -> None:
        now = asyncio.get_running_loop().time()
        if now >= self._next_trim:
            self._next_trim = now + TRIM_SECONDS
            await tick_queue.trim(self.client, self.config)

    # --- 되살리기 ---

    async def _recover(self) -> None:
        """Redis가 꺼지면서 잃은 마지막 1초쯤을 다시 넣고, 파일, 메모리 순서로 보낸다."""
        if self.is_down:
            last = await tick_queue.last_id(self.client, self.config.trade_stream)
            lost = [tick for number, tick in self._recent if last is None or tick_queue.is_newer(number, last)]
            self._recent.clear()
            if lost:
                log.warning("queue lost its last %d trades. sending them again", len(lost))
                for i in range(0, len(lost), PIPELINE):
                    await self._send_some(lost[i : i + PIPELINE])
        if self.file.exists():
            await self._send_file()
        if self.is_down:
            log.info("queue is available again. %d trades are waiting", len(self.waiting))
            self.is_down = False

    def write_file(self) -> None:
        """메모리에 있던 것을 모두 옮긴다. 그래야 파일의 것이 늘 메모리의 것보다 먼저다."""
        count = len(self.waiting)
        if not count:
            return
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.open("a", encoding="utf-8") as file:
            for _ in range(count):
                file.write(to_line(self.waiting.popleft()))
        log.warning("wrote %d trades to %s", count, self.file.name)

    async def _send_file(self) -> None:
        count = 0
        while True:
            ticks, position = await asyncio.to_thread(self._read_file)
            if not ticks:
                break
            await self._send_some(ticks)
            self._file_position = position
            count += len(ticks)
        self.file.unlink()
        self._file_position = 0
        log.info("sent %d trades from the file", count)

    def _read_file(self) -> tuple[list[Tick], int]:
        with self.file.open(encoding="utf-8") as file:
            file.seek(self._file_position)
            ticks = []
            while len(ticks) < PIPELINE and (line := file.readline()):
                if line.endswith("\n"):  # 적다가 꺼지면 마지막 줄이 잘려 있다
                    ticks.append(from_line(line))
            return ticks, file.tell()


def to_line(tick: Tick) -> str:
    return "\t".join(str(value) for value in to_fields(tick).values()) + "\n"


def from_line(line: str) -> Tick:
    values = line.rstrip("\n").split("\t")
    return from_fields([part.encode() for pair in zip(FIELDS, values, strict=True) for part in pair])
