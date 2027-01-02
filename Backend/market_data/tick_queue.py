"""Redis Streams에 체결을 넣고 읽는다(명세 1번, 7번).

다른 큐로 바꾸면 이 파일만 고친다. 메시지 번호는 Redis가 자기 시각으로 붙인다. 그 시각은 서버의 실제 시각이라
시험할 때는 clock의 시각과 CLOCK_OFFSET_SECONDS만큼 다르다. 그래서 `id_at`으로 바꿔 쓴다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NamedTuple

import redis.asyncio
from redis.exceptions import BusyLoadingError, OutOfMemoryError, ReadOnlyError, ResponseError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from market_data.config import Config
from market_data.tick import Tick, from_fields, to_fields
from shared import clock

UNAVAILABLE = (RedisConnectionError, RedisTimeoutError, BusyLoadingError, OutOfMemoryError, ReadOnlyError, OSError)
"""Redis가 지금 받지 못한다. 잠시 뒤 다시 하면 된다."""


class Message(NamedTuple):
    id: str
    fields: list[bytes]  # [칸, 값, 칸, 값, …]


class Fill(NamedTuple):
    """ticks:fill의 메시지 하나."""

    kind: str  # gap | trade | done
    gap_id: str
    values: dict[str, str]
    tick: Tick | None
    estimated: bool


def connect(config: Config) -> redis.asyncio.Redis:
    """답을 가공하지 않고 받는다. 체결이 많을 때 dict로 바꾸는 시간이 아깝다."""
    client = redis.asyncio.Redis.from_url(config.redis_url, socket_timeout=10, socket_connect_timeout=3, health_check_interval=0)
    for name in ("XREAD", "XREADGROUP", "XRANGE", "XREVRANGE", "XCLAIM"):
        client.set_response_callback(name, lambda answer, **_: answer)
    return client


def id_at(seconds: float) -> str:
    """clock의 시각 seconds에 넣은 메시지부터 읽을 때의 번호."""
    return f"{max(0, int((seconds - clock.offset_seconds()) * 1000))}-0"


def seconds_of(message_id: str) -> float:
    """메시지를 넣은 때를 clock의 시각으로."""
    return int(message_id.split("-", 1)[0]) / 1000 + clock.offset_seconds()


async def add_trades(client: redis.asyncio.Redis, stream: str, ticks: Iterable[Tick]) -> list[bytes]:
    """한 번에 보내고 답을 한 번에 받는다. 건마다 답을 기다리면 몰릴 때 느려진다."""
    async with client.pipeline(transaction=False) as pipeline:
        for tick in ticks:
            pipeline.xadd(stream, to_fields(tick))  # type: ignore[arg-type]
        return await pipeline.execute()


async def add_fill(client: redis.asyncio.Redis, stream: str, messages: Sequence[Mapping[str, str | int]]) -> None:
    async with client.pipeline(transaction=False) as pipeline:
        for message in messages:
            pipeline.xadd(stream, dict(message))  # type: ignore[arg-type]
        await pipeline.execute()


def trade_fill(gap_id: str, tick: Tick, estimated: bool) -> dict[str, str | int]:
    """order는 순서를 추정했는지다: exact | estimated."""
    return {"kind": "trade", "gap_id": gap_id, **to_fields(tick), "order": "estimated" if estimated else "exact"}


def read_fill(fields: list[bytes]) -> Fill:
    """보낸 쪽의 dict(trade_fill 등)로 되돌린다."""
    values = {key.decode(): value.decode() for key, value in zip(fields[0::2], fields[1::2], strict=True)}
    kind = values.get("kind", "")
    tick = from_fields(fields) if kind == "trade" else None
    return Fill(kind, values.get("gap_id", ""), values, tick, values.get("order") == "estimated")


async def read(client: redis.asyncio.Redis, positions: Mapping[str, str], count: int, block: float) -> dict[str, list[Message]]:
    """positions의 번호보다 뒤에 온 메시지. 없으면 block초까지 기다린다."""
    answer = await client.xread(dict(positions), count=count, block=max(1, int(block * 1000)))
    return parse(answer)


def parse(answer: Any, keep_deleted: bool = False) -> dict[str, list[Message]]:
    if not answer:
        return {}
    pairs = answer.items() if isinstance(answer, dict) else answer
    return {_text(name): messages(entries, keep_deleted) for name, entries in pairs}


def messages(entries: Any, keep_deleted: bool = False) -> list[Message]:
    """큐에서 지워진 메시지를 다시 달라고 하면 칸이 None이다. keep_deleted면 빈 칸으로 돌려준다."""
    return [Message(_text(entry[0]), entry[1] or []) for entry in entries or () if entry[1] or keep_deleted]


async def last_id(client: redis.asyncio.Redis, stream: str) -> str | None:
    found = messages(await client.xrevrange(stream, count=1))
    return found[0].id if found else None


async def trim(client: redis.asyncio.Redis, config: Config) -> None:
    """2시간 또는 정해 둔 건수 가운데 먼저 닿는 쪽에서 오래된 것부터 지운다.

    Redis는 한 번에 만 건쯤만 지운다. 지울 것이 없을 때까지 나눠 불러서, 그 사이에 다른 요청도 받게 한다.
    """
    oldest = id_at(clock.now() - config.queue_keep_seconds)
    for stream in (config.trade_stream, config.fill_stream):
        while await client.xtrim(stream, minid=oldest, approximate=True):
            pass
    while await client.xtrim(config.trade_stream, maxlen=config.queue_max_entries, approximate=True):
        pass


async def ensure_group(client: redis.asyncio.Redis, stream: str, group: str) -> None:
    """읽는 무리를 만든다. 이미 있으면 그대로 둔다. 큐에 남은 처음부터 읽는다."""
    try:
        await client.xgroup_create(stream, group, id="0", mkstream=True)
    except ResponseError as error:
        if "BUSYGROUP" not in str(error):
            raise


async def is_all_read(client: redis.asyncio.Redis, streams: Iterable[str], group: str) -> bool:
    """그 무리가 지금까지 넣은 것을 모두 읽고 표시했는지."""
    for stream in streams:
        for found in await client.xinfo_groups(stream):
            if _text(found["name"]) == group and (found["pending"] or found["lag"] or 0):
                return False
    return True


async def oldest_unread(client: redis.asyncio.Redis, stream: str, group: str) -> float | None:
    """그 무리가 처리했다고 표시하지 않은 가장 오래된 메시지를 넣은 때(clock의 시각). 다 처리했으면 None."""
    try:
        groups = await client.xinfo_groups(stream)
    except ResponseError:  # 아직 아무것도 넣지 않았다
        return None
    found = next((each for each in groups if _text(each["name"]) == group), None)
    if found and found["pending"] and (first := (await client.xpending(stream, group))["min"]):
        return seconds_of(_text(first))
    after = f"({_text(found['last-delivered-id'])}" if found else "-"
    left = messages(await client.xrange(stream, min=after, count=1))
    return seconds_of(left[0].id) if left else None


def is_newer(a: str, b: str) -> bool:
    """메시지 번호 a가 b보다 뒤인지."""
    return _parts(a) > _parts(b)


def _parts(message_id: str) -> tuple[int, int]:
    first, _, second = message_id.partition("-")
    return int(first), int(second or 0)


def _text(value: bytes | str) -> str:
    return value.decode() if isinstance(value, bytes) else value
