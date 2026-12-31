"""답할 때 쓰는 하루 봉. 읽어서 잠깐 기억해 둔다 (검증 4).

ClickHouse가 답하지 않으면 None을 준다. 주가가 필요한 칸만 "모름"이 되고
나머지는 그대로 답한다.
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import date, timedelta

from knowledge_graph.errors import PriceError
from knowledge_graph.graph.graph import Graph
from knowledge_graph.prices.daily_prices import PriceSource
from knowledge_graph.prices.market_moves import (
    MarketMoves,
    create_market_moves,
)
from knowledge_graph.scores.co_movement import find_window

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class PriceBook:
    def __init__(self, source: PriceSource) -> None:
        self._source = source
        self._entries: dict[_Key, _Entry] = {}

    async def read_moves(
        self, graph: Graph, first: date, last: date, max_age: float
    ) -> MarketMoves | None:
        """양끝을 넣는다. `max_age`초보다 오래된 것은 다시 읽는다."""
        key = first, last, len(graph.companies)
        entry = self._entries.get(key)
        if entry is None or time.monotonic() - entry.read_at > max_age:
            entry = await self._read(graph, key)
        return entry.moves

    async def read_window(
        self, graph: Graph, month_start: date, day_count: int, max_age: float
    ) -> MarketMoves | None:
        """그달 첫 거래일의 전날까지 `day_count`거래일. 모자라면 None."""
        first = month_start - timedelta(days=day_count * _DAYS_PER_TRADING_DAY)
        last = month_start - timedelta(days=1)
        moves = await self.read_moves(graph, first, last, max_age)
        if moves is None:
            return None
        return find_window(moves, month_start, day_count)

    async def _read(self, graph: Graph, key: "_Key") -> "_Entry":
        first, last, _ = key
        entry = _Entry(time.monotonic(), None)
        try:
            prices = await asyncio.to_thread(
                self._source.read_daily, first, last
            )
            moves = create_market_moves(prices, graph.companies.nodes)
            entry = _Entry(time.monotonic(), moves)
        except PriceError as error:
            _LOGGER.warning("prices: %s. answering unknown", error)
        self._entries.pop(key, None)
        self._entries[key] = entry
        while len(self._entries) > _MAX_ENTRIES:
            self._entries.pop(next(iter(self._entries)))
        return entry


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
_MAX_ENTRIES = 8
# 쉬는 날이 몰린 때에도 모자라지 않게 넉넉히 읽는다
_DAYS_PER_TRADING_DAY = 2
type _Key = tuple[date, date, int]


@dataclass(frozen=True)
class _Entry:
    read_at: float
    moves: MarketMoves | None
