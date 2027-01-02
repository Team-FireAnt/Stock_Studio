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
from knowledge_graph.errors import GraphBehindError, ResetNeededError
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
        self._has_missed_signals = False
        self._moved = asyncio.Event()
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

    async def wait_number(self, number: int) -> None:
        """그 번호까지 따라간 뒤에 돌아온다. 제때 못 가면 GraphBehindError."""
        seconds = self.graph.parameters.find(now()).catch_up_seconds
        try:
            async with asyncio.timeout(seconds):
                while self.graph.last_change < number:
                    await self._moved.wait()
        except TimeoutError as error:
            raise GraphBehindError(
                f"graph: expected change {number} within {seconds} seconds "
                f"but got {self.graph.last_change}"
            ) from error

    async def compare(self) -> list[str]:
        """메모리를 DB 전체와 맞춰 본다. 다르면 DB의 것으로 바꿔 끼운다."""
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
        return differences

    async def _follow_once(self) -> None:
        at = now()
        if at >= self._compare_at:
            await self.compare()
            self._compare_at = self._find_next_compare(at)
        parameters = self.graph.parameters.find(at)
        # 끊긴 사이의 신호는 다시 오지 않으므로 기다리지 않고 읽는다
        seconds = (
            0 if self._has_missed_signals else parameters.change_poll_seconds
        )
        rows = await asyncio.to_thread(
            self._follower.wait_rows, self.loaded, seconds
        )
        self._has_missed_signals = False
        self._apply(rows, now())

    def _find_next_compare(self, at: int) -> int:
        """하루에 한 번, 장이 모두 끝난 뒤."""
        hour = self.graph.parameters.find(at).daily_work_hour
        today = find_day_start(find_day(at)) + hour * HOUR
        return today if at < today else today + DAY

    def _apply(self, rows: GraphRows, at: int) -> None:
        applied = self.loaded.apply(rows, at)
        self._wake_waiting()
        signal = create_signal(self.graph, applied, at)
        if signal is not None:
            self.signals.send(signal)

    async def _reload(self) -> None:
        """다 올린 뒤에 바꿔 끼운다. 그동안은 앞의 것으로 답한다."""
        self._replace(await asyncio.to_thread(self._follower.load, now()))

    def _replace(self, loaded: LoadedGraph) -> None:
        self.loaded = loaded
        self._wake_waiting()
        self.signals.send(Signal(None, loaded.graph.last_change))

    def _wake_waiting(self) -> None:
        """기다리던 쪽은 저마다 자기 번호까지 왔는지 다시 본다."""
        self._moved.set()
        self._moved = asyncio.Event()

    async def _reconnect(self) -> None:
        self._has_missed_signals = True
        self._follower.close()
        with suppress(psycopg.OperationalError):
            await asyncio.sleep(_RETRY_SECONDS)
            self._follower = await asyncio.to_thread(GraphFollower, self._url)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
_RETRY_SECONDS = 1.0
