"""새로 받은 것을 계속 읽어 `지식`에 넣는 프로그램.

`python -m knowledge_graph.builder`

`지식`에 쓰는 프로그램은 하나뿐이어야 한다. 이미 하나 돌고 있으면 켜지지
않는다.
"""

import logging
import signal
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

import psycopg
from psycopg import Connection

from knowledge_graph.building.company_builder import save_overseas_companies
from knowledge_graph.building.live_builder import LiveBuilder
from knowledge_graph.building.reading_queue import ReadingQueue
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.overseas import read_overseas_companies
from knowledge_graph.prices.clickhouse_prices import ClickhousePrices
from knowledge_graph.prices.daily_prices import PriceSource
from knowledge_graph.reading.question_desk import QuestionDesk
from knowledge_graph.reading.reader_choice import create_reader
from knowledge_graph.settings import (
    load_environment,
    read_claude_key,
    read_clickhouse_settings,
    read_collector_names,
    read_database_url,
)
from knowledge_graph.sources.collector_runner import CollectorGroup
from knowledge_graph.sources.collectors import Collector, create_collectors
from knowledge_graph.storage.database import connect_database, update_tables
from knowledge_graph.storage.source_reader import has_only_sample

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def run_builder(
    url: str,
    prices: PriceSource,
    collectors: Sequence[Collector],
    is_stopping: Event,
) -> None:
    """멈추라고 할 때까지 돈다. DB와 끊기면 OperationalError다."""
    with (
        connect_database(url) as connection,
        connect_database(url) as answers,
        connect_database(url) as signals,
        closing(Workspace(connection, now())) as workspace,
        closing(_create_queue(workspace)) as queue,
        closing(CollectorGroup(url, collectors)) as group,
    ):
        update_tables(connection)
        _check_built(workspace)
        if not has_only_sample(connection):
            # 사람이 명단에 더한 해외 회사는 다시 켤 때 점이 된다
            save_overseas_companies(workspace, read_overseas_companies(), now())
        desk = _create_desk(workspace, answers)
        builder = LiveBuilder(workspace, desk, queue, prices)
        builder.close_coverage(group.find_statuses())
        signals.execute(f"LISTEN {_CHANNEL}")
        while not is_stopping.is_set():
            builder.run_once(group.find_statuses())
            _wait_signal(workspace, signals)
        builder.close_coverage(group.find_statuses())


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    load_environment()
    collectors = create_collectors(read_collector_names())
    prices = ClickhousePrices(read_clickhouse_settings())
    is_stopping = Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: is_stopping.set())
    if read_claude_key() is None:
        _LOGGER.warning("builder: no ANTHROPIC_API_KEY. articles will wait")
    while not is_stopping.is_set():
        try:
            run_builder(read_database_url(), prices, collectors, is_stopping)
        except psycopg.OperationalError as error:
            _LOGGER.warning("builder: lost PostgreSQL: %s", error)
            is_stopping.wait(_RETRY_SECONDS)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
_CHANNEL = "knowledge_graph_sources"
_RETRY_SECONDS = 1.0


def _create_queue(workspace: Workspace) -> ReadingQueue:
    parameters = workspace.graph.parameters.find(now())
    pool = ThreadPoolExecutor(parameters.reader_worker_count, "reader")
    return ReadingQueue(pool, parameters.reader_wait_seconds)


def _check_built(workspace: Workspace) -> None:
    if not workspace.graph.companies.nodes:
        raise GraphError(
            "지식.companies: expected listed companies but it is empty. "
            "run python -m knowledge_graph.load_sample or rebuild first"
        )


def _create_desk(workspace: Workspace, answers: Connection) -> QuestionDesk:
    """답을 적는 연결은 따로 둔다. 사건을 넣다 실패해도 답은 남는다."""
    parameters = workspace.graph.parameters.find(now())
    reader = create_reader(read_claude_key(), parameters)
    return QuestionDesk(answers, reader, parameters.reader_give_up_count)


def _wait_signal(workspace: Workspace, signals: Connection) -> None:
    """새 원본이나 AI의 답이 오면 바로 돌아온다."""
    parameters = workspace.graph.parameters.find(now())
    timeout = parameters.change_poll_seconds
    for _ in signals.notifies(timeout=timeout, stop_after=1):
        break


if __name__ == "__main__":
    main()
