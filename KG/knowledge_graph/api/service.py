"""서버가 답할 때 쓰는 것을 한곳에 모은다 (검증 10).

HTTP, TCP, DB 따라가기가 한 줄기(asyncio)에서 돈다. 바뀐 것을 넣는 동안
다른 답이 끼어들지 않아서 반쯤 바뀐 모습이 나가지 않는다.
"""

import asyncio
import logging
from contextlib import suppress

import psycopg

from knowledge_graph.api.price_book import PriceBook
from knowledge_graph.api.signals import Signal, SignalBoard, create_signal
from knowledge_graph.api.texts import TextReader
from knowledge_graph.clock import now
from knowledge_graph.errors import ResetNeededError
from knowledge_graph.graph.follower import GraphFollower, LoadedGraph
from knowledge_graph.graph.graph import Graph
from knowledge_graph.moments import DAY, HOUR, find_day, find_day_start
from knowledge_graph.prices.daily_prices import PriceSource
from knowledge_graph.storage.graph_rows import GraphRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class GraphService:
    """만들 때 그래프를 모두 올린다. DB가 없으면 만들어지지 않는다."""

    def __init__(self, url: str, prices: PriceSource) -> None:
        self._url = url
        self._follower = GraphFollower(url)
        self.loaded: LoadedGraph = self._follower.load(now())
        self.texts = TextReader(url)
        self.prices = PriceBook(prices)
        self.signals = SignalBoard()
        self.is_connected = True
        self._is_stopping = False
        self._compare_at = self._find_next_compare(now())

    @property
    def graph(self) -> Graph:
        return self.loaded.graph

    async def open(self) -> None:
        await self.texts.open()

    async def close(self) -> None:
        await self.texts.close()
        self._follower.close()

    def stop(self) -> None:
        """DB를 기다리던 것이 끝나면 멈춘다. 길어야 change_poll_seconds다."""
        self._is_stopping = True

    async def follow(self) -> None:
        """멈추라고 할 때까지 DB를 따라간다."""
        while not self._is_stopping:
            try:
                await self._follow_once()
                self.is_connected = True
            except ResetNeededError as error:
                _LOGGER.info("graph: %s. loading everything again", error)
                await self._reload()
            except psycopg.OperationalError as error:
                _LOGGER.warning("graph: lost PostgreSQL: %s", error)
                self.is_connected = False
                await self._reconnect()

    async def compare(self) -> list[str]:
        """메모리를 DB 전체와 맞춰 보고, DB에서 새로 올린 것으로 바꿔 끼운다.

        같아도 바꾼다. 켜 둔 동안 더한 줄의 번호는 파이썬 목록에 쌓여 자리를
        많이 쓰는데, 새로 올린 것은 모두 배열에 들어 있다. 답이 그대로라
        화면에는 다를 때만 알린다.
        """
        at = now()
        compared = await asyncio.to_thread(
            self._follower.read_compare_rows, self.loaded, at
        )
        self._apply(compared.new_rows, at)
        differences = self.loaded.find_differences(compared.fresh)
        if differences:
            _LOGGER.error(
                "graph: expected the same as PostgreSQL but %s differ. "
                "using PostgreSQL",
                ", ".join(differences),
            )
            self._replace(compared.fresh)
        else:
            self.loaded = compared.fresh
        return differences

    async def _follow_once(self) -> None:
        at = now()
        if at >= self._compare_at:
            await self.compare()
            self._compare_at = self._find_next_compare(at)
        parameters = self.graph.parameters.find(at)
        rows = await asyncio.to_thread(
            self._follower.wait_rows,
            self.loaded,
            parameters.change_poll_seconds,
        )
        self._apply(rows, now())

    def _find_next_compare(self, at: int) -> int:
        """하루에 한 번, 장이 모두 끝난 뒤."""
        hour = self.graph.parameters.find(at).graph_swap_hour
        today = find_day_start(find_day(at)) + hour * HOUR
        return today if at < today else today + DAY

    def _apply(self, rows: GraphRows, at: int) -> None:
        applied = self.loaded.apply(rows, at)
        signal = create_signal(self.graph, applied, at)
        if signal is not None:
            self.signals.send(signal)

    async def _reload(self) -> None:
        """다 올린 뒤에 바꿔 끼운다. 그동안은 앞의 것으로 답한다."""
        self._replace(await asyncio.to_thread(self._follower.load, now()))

    def _replace(self, loaded: LoadedGraph) -> None:
        self.loaded = loaded
        self.signals.send(Signal(None, loaded.graph.last_change))

    async def _reconnect(self) -> None:
        self._follower.close()
        with suppress(psycopg.OperationalError):
            await asyncio.sleep(_RETRY_SECONDS)
            self._follower = await asyncio.to_thread(GraphFollower, self._url)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
_RETRY_SECONDS = 1.0
