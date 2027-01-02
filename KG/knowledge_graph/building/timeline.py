"""`원본`에 있는 것을 안 시각 순서로 늘어놓는다 (검증 1, 15).

순서가 뒤바뀌면 나중에 안 관계로 앞의 사건에 점수를 매기게 된다.
"""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial

from knowledge_graph.building.builders import Builders
from knowledge_graph.building.coverage_builder import (
    CoverageStart,
    open_coverage,
    restore_coverage,
)
from knowledge_graph.building.holder_builder import save_holders
from knowledge_graph.building.known_time import (
    find_disclosure_moment,
    fix_known_at,
)
from knowledge_graph.building.mention_builder import save_all_mentions
from knowledge_graph.building.price_builder import (
    PRICE_SOURCE,
    PriceMonth,
    find_price_months,
    save_price_month,
)
from knowledge_graph.building.strength_updates import (
    SUPPLY_SCALE,
    update_supply_strengths,
)
from knowledge_graph.building.theme_builder import save_theme_list
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.graph.coverage import PRICE
from knowledge_graph.moments import (
    FOREVER,
    HOUR,
    convert_seconds,
    find_day,
    find_day_start,
)
from knowledge_graph.parameters import START_VALUES_BEGIN
from knowledge_graph.prices.market_moves import (
    MarketMoves,
    find_traded_values,
)
from knowledge_graph.reading.duplicates import find_best_text
from knowledge_graph.reading.source_texts import cut_article, cut_disclosure
from knowledge_graph.readings import (
    READ_BODY,
    READ_DISCLOSURE,
    READ_SUMMARY,
    READ_TITLE,
)
from knowledge_graph.source_rows import (
    Article,
    Disclosure,
    Holder,
    ThemeMember,
)
from knowledge_graph.storage.coverage_rows import CoverageVersion
from knowledge_graph.storage.known_times import KnownTimes
from knowledge_graph.storage.source_reader import (
    read_accepted_days,
    read_articles,
    read_holders,
    read_theme_members,
    read_used_disclosures,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TimelineItem:
    """`at`에 할 일 하나."""

    at: int
    order: int
    run: Callable[[], object]


@dataclass(frozen=True)
class PastRecords:
    """`원본`에는 없어서, 비우기 전에 읽어 둔 것."""

    known_times: KnownTimes
    coverage: Sequence[CoverageVersion]


class Timeline:
    """`now`까지의 일을 만든다."""

    def __init__(
        self,
        workspace: Workspace,
        builders: Builders,
        moves: MarketMoves,
        now: int,
    ) -> None:
        self._workspace = workspace
        self._builders = builders
        self._moves = moves
        self._now = now
        parameters = workspace.graph.parameters.find(now)
        self._parameters = parameters
        self._disclosure_delay = convert_seconds(
            parameters.past_disclosure_delay_seconds
        )
        self._article_delay = convert_seconds(
            parameters.past_news_delay_seconds
        )
        self._accepted_days = read_accepted_days(workspace.connection)

    def create_items(
        self, starts: Sequence[CoverageStart], past: PastRecords
    ) -> list[TimelineItem]:
        """안 시각 순서. 같은 시각이면 아래에 적은 순서다."""
        items = [
            *self._list_scale_changes(),
            *self._list_coverage(starts, past.coverage),
            *self._list_prices(past.known_times),
            *self._list_themes(past.known_times),
            *self._list_disclosures(past.known_times),
            *self._list_articles(past.known_times),
        ]
        return sorted(items, key=lambda item: (item.at, item.order))

    def _list_scale_changes(self) -> Iterator[TimelineItem]:
        """사람이 공급의 굵기 기준을 바꾼 때. 파라미터의 줄은 남아 있다."""
        for value in self._workspace.graph.parameters.values:
            is_changed = START_VALUES_BEGIN < value.starts_at <= self._now
            if value.name == SUPPLY_SCALE and is_changed:
                run = partial(self._update_strengths, value.starts_at)
                yield TimelineItem(value.starts_at, _PARAMETERS, run)

    def _update_strengths(self, at: int) -> None:
        with self._workspace.open_batch(at) as batch:
            update_supply_strengths(
                self._workspace, batch, self._builders.contracts, at
            )

    def _list_coverage(
        self,
        starts: Sequence[CoverageStart],
        versions: Sequence[CoverageVersion],
    ) -> Iterator[TimelineItem]:
        """주가의 기간은 달마다 다시 계산하면서 새로 연다."""
        for start in starts:
            run = partial(self._open_coverage, start)
            yield TimelineItem(start.starts_at, _COVERAGE, run)
        opened = {(start.data, start.source) for start in starts}
        opened.add((PRICE, PRICE_SOURCE))
        for version in versions:
            if (version.data, version.source) not in opened:
                run = partial(restore_coverage, self._workspace, version)
                yield TimelineItem(version.known_at, _COVERAGE, run)

    def _open_coverage(self, start: CoverageStart) -> None:
        with self._workspace.open_batch(start.starts_at) as batch:
            open_coverage(self._workspace, batch, start, start.starts_at)

    def _list_prices(self, known: KnownTimes) -> Iterator[TimelineItem]:
        """제때 계산하지 않은 달은 첫 거래일 0시에 안 것으로 한다."""
        days, today = self._moves.days, find_day(self._now)
        day_count = self._parameters.co_movement_days
        for first_day in find_price_months(days, today, day_count):
            at = known.price_months.get(first_day)
            is_late = at is None
            at = find_day_start(first_day) if at is None else at
            month = PriceMonth(first_day, at, is_computed_later=is_late)
            run = partial(
                save_price_month, self._workspace, self._moves, month
            )
            yield TimelineItem(at, _PRICES, run)

    def _list_themes(self, known: KnownTimes) -> Iterator[TimelineItem]:
        """한 곳에서 하루에 받은 목록이 하나다."""
        lists: dict[tuple[str, date], list[ThemeMember]] = {}
        for member in read_theme_members(self._workspace.connection):
            lists.setdefault((member.source, member.day), []).append(member)
        next_at: dict[str, int] = {}
        for (source, _), members in reversed(lists.items()):
            first = max(member.received_at for member in members)
            last = next_at.get(source, FOREVER)
            at = known.find_theme_moment(source, first, last)
            run = partial(save_theme_list, self._workspace, members, at)
            yield TimelineItem(at, _THEMES, run)
            next_at[source] = first

    def _list_disclosures(self, known: KnownTimes) -> Iterator[TimelineItem]:
        holders: dict[str, list[Holder]] = {}
        for holder in read_holders(self._workspace.connection):
            holders.setdefault(holder.disclosure_id, []).append(holder)
        for disclosure in read_used_disclosures(self._workspace.connection):
            for read, at in self._find_disclosure_reads(disclosure, known):
                run = partial(self._add_disclosure, read, at)
                yield TimelineItem(at, _DISCLOSURES, run)
                merged_at = known.merges.get(disclosure.id, at)
                run = partial(self._merge_same, read, max(at, merged_at))
                yield TimelineItem(max(at, merged_at), _MERGES, run)
            if disclosure.id in holders:
                rows = holders[disclosure.id]
                yield self._create_holder_item(disclosure, rows, known)

    def _create_holder_item(
        self,
        disclosure: Disclosure,
        holders: Sequence[Holder],
        known: KnownTimes,
    ) -> TimelineItem:
        at = known.holders.get(
            disclosure.id, self._find_past_moment(disclosure)
        )
        run = partial(save_holders, self._workspace, disclosure, holders, at)
        return TimelineItem(at, _DISCLOSURES, run)

    def _find_disclosure_reads(
        self, disclosure: Disclosure, known: KnownTimes
    ) -> list[tuple[Disclosure, int]]:
        """실시간으로 받은 것은 제목을 안 때와 표를 읽은 때가 따로다."""
        if not disclosure.is_live:
            return [(disclosure, self._find_past_moment(disclosure))]
        times = known.disclosures
        title_at = times.get((disclosure.id, READ_TITLE))
        table_at = times.get((disclosure.id, READ_DISCLOSURE))
        waiting = cut_disclosure(disclosure, READ_TITLE)
        reads = [(waiting, title_at), (disclosure, table_at)]
        found = [(read, at) for read, at in reads if at is not None]
        at = disclosure.received_at + self._disclosure_delay
        return found or [(disclosure, at)]

    def _find_past_moment(self, disclosure: Disclosure) -> int:
        accepted_on = self._accepted_days.get(disclosure.id)
        return find_disclosure_moment(
            disclosure, accepted_on, self._disclosure_delay
        )

    def _add_disclosure(self, disclosure: Disclosure, at: int) -> None:
        traded_values = find_traded_values(self._moves, find_day(at))
        self._builders.disclosures.add(
            disclosure, fix_known_at(at), traded_values
        )

    def _merge_same(self, disclosure: Disclosure, at: int) -> None:
        traded_values = find_traded_values(self._moves, find_day(at))
        self._builders.disclosures.merge_same(
            disclosure, fix_known_at(at), traded_values
        )

    def _list_articles(self, known: KnownTimes) -> Iterator[TimelineItem]:
        articles = read_articles(self._workspace.connection)
        for article in articles:
            for read_from, at in self._find_article_reads(article, known):
                run = partial(self._add_article, article, read_from, at)
                yield TimelineItem(at, _ARTICLES, run)
        if articles:
            first_day = find_day(articles[0].published_at)
            yield from self._list_mention_days(first_day, known)

    def _find_article_reads(
        self, article: Article, known: KnownTimes
    ) -> list[tuple[str, int]]:
        """무엇을 언제 읽었는지. 옛 기사는 있는 글을 한 번만 읽는다."""
        best = find_best_text(article)[0]
        if not article.is_live:
            return [(best, article.published_at + self._article_delay)]
        found = [
            (level, known.articles[article.id, level])
            for level in (READ_TITLE, READ_SUMMARY, READ_BODY)
            if (article.id, level) in known.articles
        ]
        return found or [(best, article.received_at + self._article_delay)]

    def _add_article(self, article: Article, read_from: str, at: int) -> None:
        traded_values = find_traded_values(self._moves, find_day(at))
        self._builders.articles.add(
            cut_article(article, read_from),
            read_from,
            fix_known_at(at),
            traded_values,
        )

    def _list_mention_days(
        self, first_day: date, known: KnownTimes
    ) -> Iterator[TimelineItem]:
        """하루에 한 번 하는 일. 아직 오지 않은 시각은 만들지 않는다."""
        day, hour = first_day, self._parameters.daily_work_hour
        while (at := find_day_start(day) + hour * HOUR) <= self._now:
            at = known.mention_days.get(day, at)
            run = partial(save_all_mentions, self._workspace, at)
            yield TimelineItem(at, _DAILY, run)
            day += timedelta(days=1)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

(
    _PARAMETERS,
    _COVERAGE,
    _PRICES,
    _THEMES,
    _DISCLOSURES,
    _MERGES,
    _ARTICLES,
    _DAILY,
) = range(8)
