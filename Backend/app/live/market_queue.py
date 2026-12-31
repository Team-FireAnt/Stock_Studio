"""큐의 체결을 읽는다(틱큐 명세 5). 전략마다 읽지 않고 여기서 한 번만 읽어 나눠 준다.

나중에 채운 체결(`ticks:fill`)은 읽지 않는다. 이미 한 판단과 체결은 바꾸지 않기 때문이다.
"""

from __future__ import annotations

import logging
from collections import deque

from redis.asyncio import Redis

from app.matching import MarketTrade
from market_data import tick, tick_queue
from shared import clock

log = logging.getLogger(__name__)

UNAVAILABLE = tick_queue.UNAVAILABLE
_READ_COUNT = 1_000  # Redis가 요청을 하나씩 처리하므로 크게 읽지 않는다(틱큐 명세 9)
_OVERLAP_SECONDS = 60  # 멈추기 직전에 읽고 처리하지 못한 것이 있을 수 있다. 두 번 처리해도 결과는 같다
_RECENT_SECONDS = 15
_KST_SECONDS = 9 * 3_600


def day_of(t: float) -> int:
    """한국 날짜의 번호. 누적 거래량은 날마다 0부터 센다."""
    return int(t + _KST_SECONDS) // 86_400


class MarketQueue:
    def __init__(self, client: Redis, stream: str) -> None:
        self._client = client
        self._stream = stream
        self._last: dict[str, tuple[int, int]] = {}  # 종목 → (날, 누적 거래량)
        self.position = "0-0"

    def start(self, saved: str | None) -> None:
        """멈췄던 데보다 조금 앞부터 읽는다. 처음이면 지금부터 읽는다."""
        begin = clock.now() if saved is None else tick_queue.seconds_of(saved) - _OVERLAP_SECONDS
        self.position = tick_queue.id_at(begin)

    async def read(self, wait_seconds: float = 1.0) -> list[MarketTrade]:
        """새 체결. 누적 거래량이 앞 체결보다 크지 않으면 늦게 왔거나 같은 체결이라 넘긴다."""
        answer = await tick_queue.read(self._client, {self._stream: self.position}, _READ_COUNT, wait_seconds)
        trades = []
        for message in answer.get(self._stream, ()):
            self.position = message.id
            try:
                found = tick.from_fields(message.fields)
            except (tick.QueueError, ValueError):
                log.exception("skipping a broken queue message %s", message.id)
                continue
            place = (day_of(found.ts), found.cum_volume)
            if place <= self._last.get(found.symbol, (0, 0)):
                continue
            self._last[found.symbol] = place
            trades.append(MarketTrade(found.symbol, found.price, found.volume, found.cum_volume, found.ts, found.recv_ts / 1_000_000))
        return trades


class RecentTrades:
    """방금 난 체결을 잠깐 기억한다. 주문이나 보유가 생겼다는 소식이 그 뒤의 체결보다 늦게 올 수 있어서다."""

    def __init__(self) -> None:
        self._trades: dict[str, deque[MarketTrade]] = {}

    def add(self, trade: MarketTrade) -> None:
        trades = self._trades.setdefault(trade.code, deque())
        trades.append(trade)
        while trades[0].received < trade.received - _RECENT_SECONDS:
            trades.popleft()

    def of(self, code: str) -> list[MarketTrade]:
        return list(self._trades.get(code, ()))
