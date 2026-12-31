"""전략 실행을 시험하는 시장. 체결은 큐로, 끝난 봉은 시세 서버의 WebSocket으로 나간다."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from redis.asyncio import Redis

from app.services import Services
from app.trader import Trader
from market_data import tick_queue
from market_data.config import Config
from market_data.tick import Tick
from tests.app.standins import CHIP, MarketServer, MarketSocket

if TYPE_CHECKING:
    from tests.app.conftest import FakeClock


async def until[T](look: Callable[[], Awaitable[T]], seconds: float = 8) -> T:
    """참인 값이 나올 때까지 본다. 다른 프로그램이 하는 일이라 언제 끝나는지 정할 수 없다."""
    try:
        async with asyncio.timeout(seconds):
            while not (found := await look()):
                await asyncio.sleep(0.01)
            return found
    except TimeoutError:
        raise AssertionError(f"never happened: {await look()!r}") from None


@dataclass
class Exchange:
    now: FakeClock
    server: MarketServer
    socket: MarketSocket
    queue: Redis
    config: Config
    traded: dict[str, int] = field(default_factory=dict)

    async def trade(self, price: int, shares: int = 1, code: str = CHIP, *, repeat: bool = False) -> None:
        """체결 하나. repeat이면 앞의 것과 같은 체결을 또 보낸다."""
        stock = self.server.stocks[code]
        stock.volume += 0 if repeat else shares
        stock.price = price
        tick = Tick(
            symbol=code, ts=int(self.now()), recv_ts=int(self.now() * 1_000_000), venue="KRX", price=price, volume=shares, side="buy",
            cum_volume=stock.volume, sell_n=None, buy_n=None, sell_vol=None, buy_vol=None, value=None, change=None, key_id="test",
        )  # fmt: skip
        await tick_queue.add_trades(self.queue, self.config.trade_stream, [tick])
        self.now.move(0.01)

    def add_bar(self, t: int, close: int, code: str = CHIP, *, opened: int | None = None) -> list[Any]:
        """시세 서버에 봉을 더한다. 아직 알리지는 않는다."""
        opened = close if opened is None else opened
        row = [t, opened, max(opened, close), min(opened, close), close, 100, 100 * close, "regular", 70_000]
        self.server.bars.setdefault(code, []).append(row)
        return row

    async def end_minute(self, close: int = 70_000, *, gap: str | None = None, **others: int) -> int:
        """지금 분을 끝낸다. 늦은 체결까지 담은 봉은 2초 뒤에 온다. gap은 빠진 체결이 있는 종목이다."""
        t = int(self.now() // 60 + 1) * 60
        self.now.t = t + 2.0
        for code, price in {CHIP: close, **{name.removeprefix("s"): price for name, price in others.items()}}.items():
            await self.socket.send_bars(code, [self.add_bar(t, price, code)], has_gap=code == gap)
        return t


@dataclass
class RunningTrader:
    trader: Trader
    task: asyncio.Task[None]

    @classmethod
    async def start(cls, services: Services, exchange: Exchange, folder: Path) -> Self:
        trader = Trader(services, exchange.queue, config=exchange.config, bars_url=exchange.socket.url, folder=folder)
        task = asyncio.create_task(trader.run())
        await asyncio.wait_for(trader.is_ready.wait(), 5)
        return cls(trader, task)

    async def stop(self) -> None:
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)
