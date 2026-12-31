"""켜 둔 수집기를 돌리고, 언제까지 잘 받았는지 기억한다 (검증 25)."""

import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from threading import Event

from psycopg import Connection

from knowledge_graph.clock import now
from knowledge_graph.errors import CollectorError
from knowledge_graph.sources.collectors import Collected, Collector
from knowledge_graph.sources.source_store import (
    save_article_body,
    save_articles,
    save_disclosures,
    save_holders,
    save_theme_members,
)
from knowledge_graph.storage.database import connect_database
from knowledge_graph.storage.waiting_rows import read_articles_without_body

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceStatus:
    """`last_good_at`은 마지막으로 잘 받은 시각이다. 아직이면 None이다."""

    source: str
    data: tuple[str, ...]
    last_good_at: int | None = None


class CollectorRunner:
    """수집기 하나를 되풀이해 부르고 받은 것을 `원본`에 넣는다."""

    def __init__(self, collector: Collector) -> None:
        self._collector = collector
        self._last_good_at: int | None = None

    @property
    def status(self) -> SourceStatus:
        collector = self._collector
        return SourceStatus(
            collector.source, collector.data, self._last_good_at
        )

    def run(self, url: str, is_stopping: Event) -> None:
        with connect_database(url) as connection:
            while not is_stopping.is_set():
                self.run_once(connection)
                is_stopping.wait(self._collector.pause_seconds)

    def run_once(self, connection: Connection) -> None:
        """받지 못했으면 적어 두고 넘어간다. 끊긴 때는 `status`로 안다."""
        source = self._collector.source
        wanted = read_articles_without_body(connection, source)
        started_at = now()
        try:
            collected = self._collector.collect(wanted)
        except CollectorError as error:
            _LOGGER.warning("collector %s: %s", source, error)
            return
        _save(connection, collected)
        # 받는 동안 새로 나온 것은 다음에 받으므로 시작한 때까지만 안다
        self._last_good_at = started_at


class CollectorGroup:
    """수집기마다 스레드와 연결을 하나씩 준다. `close`하면 모두 멈춘다."""

    def __init__(self, url: str, collectors: Sequence[Collector]) -> None:
        self._is_stopping = Event()
        self._runners = [CollectorRunner(item) for item in collectors]
        self._pool = ThreadPoolExecutor(max(1, len(collectors)), "collector")
        self._running = [
            self._pool.submit(runner.run, url, self._is_stopping)
            for runner in self._runners
        ]

    def find_statuses(self) -> list[SourceStatus]:
        """수집기가 에러로 멈췄으면 그 에러를 낸다."""
        for running in self._running:
            if running.done():
                running.result()
        return [runner.status for runner in self._runners]

    def close(self) -> None:
        self._is_stopping.set()
        self._pool.shutdown()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)


def _save(connection: Connection, collected: Collected) -> None:
    save_disclosures(connection, collected.disclosures)
    save_holders(connection, collected.holders)
    save_theme_members(connection, collected.theme_members)
    save_articles(connection, collected.articles)
    for article, body in collected.bodies.items():
        save_article_body(connection, article, body, now())
