"""시세 시험에서 함께 쓰는 도구."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import socket
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import uvicorn
from websockets.asyncio.client import ClientConnection, connect

from market_data import tick_queue
from market_data.config import Config
from market_data.sample_market import DayTicks
from market_data.tick import SIDES, Tick

BACKEND = Path(__file__).resolve().parents[2]


async def until(condition: Callable[[], Any], seconds: float = 10.0, what: str = "") -> Any:
    """참이 될 때까지 기다린다. 정해진 시간을 자는 것보다 빠르고 느린 컴퓨터에서도 맞다."""
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    while True:
        found = condition()
        if isinstance(found, Awaitable):
            found = await found
        if found:
            return found
        assert loop.time() < end, f"waited {seconds} seconds for {what or condition}"
        await asyncio.sleep(0.02)


@contextlib.asynccontextmanager
async def serving(app: Any, send_buffer: int = 0) -> AsyncIterator[str]:
    """앱을 빈 포트에 켜고 "127.0.0.1:포트"를 준다. send_buffer를 주면 운영체제가 대신 쌓아 두는 양을 줄여, 느린 화면이 금방 드러난다."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", access_log=False, timeout_graceful_shutdown=1, ws_max_size=65_536, ws_per_message_deflate=False))
    task = asyncio.create_task(server.serve())
    while not server.started:
        if task.done():
            task.result()
            raise AssertionError("the server stopped while starting")
        await asyncio.sleep(0.01)
    listening = server.servers[0].sockets[0]
    if send_buffer:
        listening.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, send_buffer)  # 받은 연결이 물려받는다
    try:
        yield f"127.0.0.1:{listening.getsockname()[1]}"
    finally:
        server.should_exit = True
        await task


@contextlib.asynccontextmanager
async def running(work: Awaitable[Any]) -> AsyncIterator[asyncio.Task[Any]]:
    """뒤에서 도는 일을 켜 두었다가 끈다. 그사이 잘못되어 멈췄으면 시험도 실패한다."""
    task = asyncio.ensure_future(work)
    try:
        yield task
        if task.done():
            task.result()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class Screen:
    """/ws/market에 붙은 화면 하나. 받은 메시지를 종류마다 모은다."""

    def __init__(self, connection: ClientConnection) -> None:
        self.socket = connection
        self.messages: list[tuple[float, dict[str, Any]]] = []  # (받은 때, 메시지)
        self._reading = asyncio.create_task(self._read())

    async def _read(self) -> None:
        loop = asyncio.get_running_loop()
        async for text in self.socket:
            self.messages.append((loop.time(), json.loads(text)))

    async def watch(self, ticks: Sequence[str] = (), quotes: Sequence[str] = (), orderbook: Sequence[str] = ()) -> None:
        await self.socket.send(json.dumps({"type": "watch", "ticks": list(ticks), "quotes": list(quotes), "orderbook": list(orderbook)}))

    def of(self, *kinds: str) -> list[dict[str, Any]]:
        return [message for _, message in self.messages if message["type"] in kinds]

    async def wait(self, kind: str, count: int = 1, seconds: float = 10.0) -> dict[str, Any]:
        """그 종류를 count개 받을 때까지 기다려 마지막 것을 준다."""
        await until(lambda: len(self.of(kind)) >= count, seconds, f"{count} {kind}")
        return self.of(kind)[count - 1]

    @property
    def cums(self) -> list[int]:
        """받은 틱의 누적 거래량. snapshot이 오면 그것으로 갈아 끼운다(화면이 하는 일)."""
        found: list[int] = []
        for message in self.of("ticks", "snapshot"):
            rows = [row[4] for row in message["rows"]]
            found = rows if message["type"] == "snapshot" else found + rows
        return found


@contextlib.asynccontextmanager
async def screen(address: str, headers: dict[str, str] | None = None) -> AsyncIterator[Screen]:
    async with connect(f"ws://{address}/ws/market", additional_headers=headers, max_size=None, compression=None) as connection:
        found = Screen(connection)
        try:
            yield found
        finally:
            found._reading.cancel()
            await asyncio.gather(found._reading, return_exceptions=True)


class Proxy:
    """Redis나 ClickHouse의 앞에 서서, 그것이 멈춘 것처럼 연결을 끊고 받지 않는다."""

    def __init__(self, port: int) -> None:
        self.target = port
        self.port = 0
        self._server: asyncio.Server | None = None
        self._pipes: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        assert self._server is not None
        self._server.close()
        for pipe in list(self._pipes):
            pipe.cancel()
        await asyncio.gather(*self._pipes, return_exceptions=True)

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        there, back = await asyncio.open_connection("127.0.0.1", self.target)
        pipes = [asyncio.create_task(self._pipe(reader, back)), asyncio.create_task(self._pipe(there, writer))]
        self._pipes.update(pipes)
        await asyncio.wait(pipes, return_when=asyncio.FIRST_COMPLETED)
        for pipe in pipes:
            pipe.cancel()
            self._pipes.discard(pipe)
        for each in (back, writer):
            each.close()

    @staticmethod
    async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError):
            while data := await reader.read(65_536):
                writer.write(data)
                await writer.drain()


def start_program(module: str, config: Config, *arguments: str, **environment: str) -> subprocess.Popen[str]:
    """프로그램을 따로 켠다. 갑자기 죽이는 시험에 쓴다. 어디에 붙을지는 config의 것을 넘긴다."""
    settings = {
        "MARKET_SOURCE": config.source, "CLICKHOUSE_DB": config.clickhouse_db, "REDIS_URL": config.redis_url, "STOCKSTUDIO_VAR": str(config.var), "MARKET_QUEUE_PREFIX": config.queue_prefix,
        "CLOCK_OFFSET_SECONDS": os.environ.get("CLOCK_OFFSET_SECONDS", "0"), "PYTHONUNBUFFERED": "1", **environment,
    }  # fmt: skip
    return subprocess.Popen([sys.executable, "-m", module, *arguments], cwd=BACKEND, env={**os.environ, **settings}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


async def send(config: Config, ticks: Iterable[Tick]) -> None:
    """수집기 대신 큐에 체결을 넣는다."""
    client = tick_queue.connect(config)
    try:
        await tick_queue.add_trades(client, config.trade_stream, ticks)
    finally:
        await client.aclose()


async def send_fills(config: Config, messages: Sequence[dict[str, str | int]]) -> None:
    client = tick_queue.connect(config)
    try:
        await tick_queue.add_fill(client, config.fill_stream, messages)
    finally:
        await client.aclose()


def made_ticks(ticks: DayTicks, first: int = 0, last: int | None = None, received: float | None = None) -> list[Tick]:
    """지어낸 하루의 [first, last)번째를 수집기가 만드는 모양으로. received가 없으면 체결되고 0.4초 뒤에 받은 것으로 친다."""
    found = []
    for i in range(first, len(ticks) if last is None else last):
        moment = int(((ticks.time[i] + 0.4) if received is None else received) * 1_000_000)
        found.append(Tick(
            ticks.code, int(ticks.ts[i]), moment, "NXT" if ticks.nxt[i] else "KRX", int(ticks.price[i]), int(ticks.volume[i]), SIDES[ticks.side[i]], int(ticks.cum_volume[i]),
            int(ticks.sell_n[i]), int(ticks.buy_n[i]), int(ticks.sell_vol[i]), int(ticks.buy_vol[i]), int(ticks.amount[i]) // 1_000_000, int(ticks.price[i]) - ticks.prev_close, "test",
        ))  # fmt: skip
    return found


def simple_ticks(code: str, moments: Sequence[float], price: int = 10_000, volume: int = 10, start: int = 0) -> list[Tick]:
    """모양만 필요할 때 쓰는 단순한 체결."""
    ticks = []
    cum = start
    for i, moment in enumerate(moments):
        cum += volume
        count = (start // volume if volume else 0) + i + 1
        ticks.append(Tick(code, int(moment), int(moment * 1_000_000), "KRX", price + i % 7 * 10, volume, "buy", cum, 0, count, 0, cum, None, 100, "test"))
    return ticks


def same(a: np.ndarray, b: np.ndarray) -> bool:
    return a.dtype == b.dtype and len(a) == len(b) and a.tobytes() == b.tobytes()
