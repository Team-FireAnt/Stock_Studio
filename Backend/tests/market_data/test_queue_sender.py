"""큐가 꽉 차도 오래된 것을 지우고 스스로 다시 넣는다."""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import replace

import pytest
import redis.asyncio
from redis.exceptions import OutOfMemoryError

from market_data import queue_sender, tick_queue
from market_data.config import Config
from market_data.queue_sender import QueueSender
from market_data.tick import Tick
from tests.market_data.helpers import running, simple_ticks, until

OLD = 30_000  # Redis가 한 번에 지우는 만 건보다 많다


async def add_old(queue: redis.asyncio.Redis, stream: str) -> None:
    """세 시간 전에 넣은 메시지."""
    start = int((time.time() - 3 * 3600) * 1000)
    async with queue.pipeline(transaction=False) as pipeline:
        for i in range(OLD):
            pipeline.xadd(stream, {"n": i}, id=f"{start}-{i + 1}")
        await pipeline.execute()


async def test_trim_removes_everything_old_at_once(config: Config) -> None:
    queue = tick_queue.connect(config)
    for stream in (config.trade_stream, config.fill_stream):
        await add_old(queue, stream)
    await tick_queue.trim(queue, config)
    for stream in (config.trade_stream, config.fill_stream):
        assert await queue.xlen(stream) < 200  # 덩어리(100건)째로 지워서 조금 남을 수 있다
    await queue.aclose()


async def test_trim_keeps_the_newest_when_there_are_too_many(config: Config) -> None:
    queue = tick_queue.connect(config)
    await add_old(queue, config.trade_stream)
    await tick_queue.trim(queue, replace(config, queue_keep_seconds=86_400, queue_max_entries=1_000))
    left = tick_queue.messages(await queue.xrange(config.trade_stream))
    assert 1_000 <= len(left) < 1_200
    assert left[-1].fields == [b"n", str(OLD - 1).encode()]
    await queue.aclose()


async def test_a_full_queue_recovers_by_itself(config: Config, monkeypatch: pytest.MonkeyPatch) -> None:
    """메모리 한도에 닿은 Redis는 넣는 것만 거절하고 지우는 것은 받는다. 시험에서는 건수로 흉내 낸다."""
    monkeypatch.setattr(queue_sender, "TRIM_SECONDS", 0.2)
    add_trades = tick_queue.add_trades

    async def add_if_there_is_room(client: redis.asyncio.Redis, stream: str, ticks: Iterable[Tick]) -> list[bytes]:
        if await client.xlen(stream) >= OLD:
            raise OutOfMemoryError("command not allowed when used memory > 'maxmemory'.")
        return await add_trades(client, stream, ticks)

    monkeypatch.setattr(tick_queue, "add_trades", add_if_there_is_room)
    queue = tick_queue.connect(config)
    now = time.time()
    ticks = simple_ticks("990010", [now + i / 1000 for i in range(500)])
    sender = QueueSender(replace(config, memory_ticks=100))  # 꽉 찬 동안 파일에도 적게 한다
    async with running(sender.run()):
        await until(lambda: sender._next_trim, what="the first trim")  # 꽉 차기 전에 한 번 지웠다
        await add_old(queue, config.trade_stream)
        for tick in ticks:
            sender.put(tick)
        await until(lambda: sender.sent >= len(ticks) and not sender.is_down, what="the queue to have room again")
    stored = [message.fields for message in tick_queue.messages(await queue.xrange(config.trade_stream))]
    found = [dict(zip(fields[0::2], fields[1::2], strict=True)).get(b"cum_volume") for fields in stored]
    assert [int(value) for value in found if value] == [tick.cum_volume for tick in ticks]
    assert not sender.file.exists()
    await sender.close()
    await queue.aclose()
