"""실시간으로 받은 것을 `지식`에 넣는다 (검증 2, 5, 8, 9, 27).

공시를 먼저 하고, AI의 답을 기다리는 기사는 두고 다음 것을 한다. 자료 하나가
잘못돼도 그것만 적어 두고 넘어간다.
"""

import logging
from collections.abc import Callable, Hashable, Sequence
from functools import partial

from psycopg import DataError, IntegrityError

from knowledge_graph.building.builders import create_builders
from knowledge_graph.building.contract_book import read_contract_book
from knowledge_graph.building.daily_work import DailyWork
from knowledge_graph.building.holder_builder import save_holders
from knowledge_graph.building.known_time import create_live_clock
from knowledge_graph.building.reading_queue import ReadingQueue
from knowledge_graph.building.source_watch import SourceWatch
from knowledge_graph.building.theme_builder import save_theme_list
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.clock import now
from knowledge_graph.errors import GraphError
from knowledge_graph.moments import DAY, FOREVER
from knowledge_graph.prices.daily_prices import PriceSource
from knowledge_graph.reading.duplicates import find_best_text
from knowledge_graph.reading.question_desk import OpenQuestion, QuestionDesk
from knowledge_graph.source_rows import (
    Article,
    Disclosure,
    Holder,
    ThemeMember,
)
from knowledge_graph.sources.collector_runner import SourceStatus
from knowledge_graph.storage.source_reader import read_holders
from knowledge_graph.storage.waiting_rows import (
    read_decided_articles,
    read_newest_theme_lists,
    read_recent_disclosures,
    read_waiting_articles,
    read_waiting_disclosures,
    read_waiting_reports,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class LiveBuilder:
    """`지식`에 쓰는 하나뿐인 프로그램이 하나만 만든다."""

    def __init__(
        self,
        workspace: Workspace,
        desk: QuestionDesk,
        queue: ReadingQueue,
        prices: PriceSource,
    ) -> None:
        connection = workspace.connection
        book = read_contract_book(connection, workspace.directory)
        self._workspace = workspace
        self._builders = create_builders(workspace, book, desk)
        self._queue = queue
        self._clock = create_live_clock(workspace)
        self._daily = DailyWork(workspace, prices)
        self._watch = SourceWatch(workspace)
        self._finished: set[Hashable] = set()
        since = self._find_window_start()
        for article in read_decided_articles(connection, since):
            self._builders.articles.remember(article)
        self._comparing = read_recent_disclosures(connection, since)

    def close_coverage(self, statuses: Sequence[SourceStatus]) -> None:
        """켤 때와 끌 때 부른다. 수집기가 있는 자료의 기간을 닫는다."""
        self._watch.close_all(statuses, now())

    def run_once(self, statuses: Sequence[SourceStatus] = ()) -> None:
        """새로 온 것을 넣는다. 답을 기다리는 것은 다음에 다시 본다."""
        self._daily.run_due(now(), self._clock)
        since = self._find_window_start()
        self._add_disclosures(since)
        self._merge_same_events()
        self._save_themes()
        self._save_holders(since)
        unread = self._add_articles(since)
        self._watch.check(statuses, unread, now())

    def _find_window_start(self) -> int:
        """이보다 먼저 받은 것은 다시 켜도 새로 온 것으로 치지 않는다."""
        moment = now()
        parameters = self._workspace.graph.parameters.find(moment)
        return moment - parameters.event_window_days * DAY

    def _add_disclosures(self, since: int) -> None:
        connection = self._workspace.connection
        for disclosure in read_waiting_disclosures(connection, since):
            has_table = disclosure.fields is not None
            key = "disclosure", disclosure.id, has_table
            self._finish(key, partial(self._add_disclosure, disclosure))

    def _add_disclosure(self, disclosure: Disclosure) -> bool:
        event = self._builders.disclosures.add(
            disclosure, self._clock, self._daily.traded_values
        )
        if event is not None:
            self._comparing.append(disclosure)
        return True

    def _merge_same_events(self) -> None:
        """답이 다 온 공시만 모으고 나머지는 남겨 둔다."""
        self._comparing = [
            disclosure
            for disclosure in self._comparing
            if not self._finish(
                ("same event", disclosure.id, disclosure.fields is not None),
                partial(self._merge_same_event, disclosure),
            )
        ]

    def _merge_same_event(self, disclosure: Disclosure) -> bool:
        builder = self._builders.disclosures
        questions = builder.find_open_questions(disclosure, self._clock())
        if self._ask(questions):
            return False
        builder.merge_same(disclosure, self._clock, self._daily.traded_values)
        return True

    def _ask(self, questions: Sequence[OpenQuestion]) -> bool:
        """물을 것이 있었으면 True. 답은 다음에 다시 볼 때 와 있다."""
        self._queue.ask(questions)
        return bool(questions)

    def _save_themes(self) -> None:
        lists = read_newest_theme_lists(self._workspace.connection)
        for (source, day), members in lists.items():
            key = "themes", source, day, len(members)
            self._finish(key, partial(self._save_theme_list, members))

    def _save_theme_list(self, members: Sequence[ThemeMember]) -> bool:
        save_theme_list(self._workspace, members, self._clock())
        return True

    def _save_holders(self, since: int) -> None:
        connection = self._workspace.connection
        for report in read_waiting_reports(connection, since):
            holders = read_holders(connection, [report.id])
            key = "holders", report.id, len(holders)
            self._finish(key, partial(self._save_report, report, holders))

    def _save_report(
        self, report: Disclosure, holders: Sequence[Holder]
    ) -> bool:
        save_holders(self._workspace, report, holders, self._clock())
        return True

    def _add_articles(self, since: int) -> dict[str, int]:
        """곳마다, 못 읽고 남은 기사 가운데 가장 먼저 온 때를 돌려준다."""
        unread: dict[str, int] = {}
        for item in read_waiting_articles(self._workspace.connection, since):
            article = item.article
            read_from = find_best_text(article)[0]
            key = "article", article.id, read_from
            run = partial(self._add_article, article, read_from)
            if not self._finish(key, run):
                first = unread.get(article.source, FOREVER)
                unread[article.source] = min(first, item.arrived_at)
        return unread

    def _add_article(self, article: Article, read_from: str) -> bool:
        builder = self._builders.articles
        questions = builder.find_open_questions(
            article, read_from, self._clock()
        )
        if self._ask(questions):
            return False
        return builder.add(
            article, read_from, self._clock, self._daily.traded_values
        )

    def _finish(self, key: Hashable, run: Callable[[], bool]) -> bool:
        """`run`이 True를 주면 끝난 것이고, 끝난 것은 다시 하지 않는다.

        자료가 잘못된 것이면 적어 두고 다시 켤 때까지 건너뛴다.
        """
        if key in self._finished:
            return True
        try:
            is_finished = run()
        except (GraphError, DataError, IntegrityError) as error:
            _LOGGER.error("%s: %s. skipping it", key, error)
            is_finished = True
        if is_finished:
            self._finished.add(key)
        return is_finished


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_LOGGER = logging.getLogger(__name__)
