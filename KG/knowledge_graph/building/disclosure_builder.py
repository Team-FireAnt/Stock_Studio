"""공시 하나로 사건과 관계를 만든다 (검증 2, 3, 8, 22).

AI에게 읽히지 않는다. 표를 읽을 수 없으면 까닭을 남기고 그 공시만 건너뛴다.
같은 일을 다룬 기사가 먼저 와 있으면 기사를 공시의 사건으로 모은다.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from knowledge_graph.building.contract_book import ContractBook
from knowledge_graph.building.contract_builder import ContractBuilder
from knowledge_graph.building.disclosure_planner import (
    DisclosurePlan,
    DisclosurePlanner,
)
from knowledge_graph.building.event_builder import EventBuilder
from knowledge_graph.building.event_finder import (
    EventFinder,
    KnownEvent,
    NewItem,
)
from knowledge_graph.building.known_time import KnownClock
from knowledge_graph.building.score_builder import save_event_scores
from knowledge_graph.building.trading_gap_builder import save_trading_gap
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.disclosures.titles import parse_title
from knowledge_graph.reading.question_desk import OpenQuestion
from knowledge_graph.reading.source_texts import format_disclosure
from knowledge_graph.readings import READ_DISCLOSURE, Reading
from knowledge_graph.source_rows import Disclosure
from knowledge_graph.storage.event_rows import (
    EventSource,
    SourceReference,
    find_source_events,
    read_event_sources,
)
from knowledge_graph.storage.review_rows import Unresolved, save_unresolved

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class DisclosureBuilder:
    def __init__(
        self,
        workspace: Workspace,
        book: ContractBook,
        events: EventBuilder,
        finder: EventFinder,
    ) -> None:
        self._workspace = workspace
        self._contracts = ContractBuilder(workspace, book)
        self._planner = DisclosurePlanner(workspace, self._contracts)
        self._events = events
        self._finder = finder

    def add(
        self,
        disclosure: Disclosure,
        clock: KnownClock,
        traded_values: Mapping[int, float],
    ) -> int | None:
        """만들거나 고친 사건의 번호. 사건으로 만들지 않는 공시면 None.

        AI의 답을 기다리지 않는다. 넣은 다음에 `merge_same`을 부른다.
        """
        title = parse_title(disclosure.title)
        if title is None:
            return None
        plan = self._planner.create_plan(disclosure, title)
        if plan is None:
            return None
        if isinstance(plan, Unresolved):
            self._save_problem(disclosure, plan, clock())
            return None
        plan = self._choose_event(disclosure, plan, clock())
        return self._save(disclosure, plan, clock(), traded_values)

    def find_open_questions(
        self, disclosure: Disclosure, at: int
    ) -> list[OpenQuestion]:
        """`merge_same`을 부르기 전에 답을 받아 두면 좋은 질문."""
        comparison = self._find_comparison(disclosure, at)
        if comparison is None:
            return []
        return self._finder.find_open_questions(
            comparison.item, comparison.article_events
        )

    def merge_same(
        self,
        disclosure: Disclosure,
        clock: KnownClock,
        traded_values: Mapping[int, float],
    ) -> None:
        """기사가 먼저 만든 같은 일의 사건을 이 공시의 사건으로 모은다."""
        comparison = self._find_comparison(disclosure, clock())
        if comparison is None:
            return
        kept, item = comparison.event, comparison.item
        for known in comparison.article_events:
            if self._finder.is_same(item, known):
                self._merge(known.number, kept, clock(), traded_values)

    def _save_problem(
        self, disclosure: Disclosure, problem: Unresolved, known_at: int
    ) -> None:
        source = SourceReference(disclosure=disclosure.id)
        with self._workspace.open_batch(known_at) as batch:
            save_unresolved(batch, known_at, source, problem)

    def _choose_event(
        self, disclosure: Disclosure, plan: DisclosurePlan, at: int
    ) -> DisclosurePlan:
        """금액과 상대까지 같은 기사의 사건이 있으면 거기에 붙인다."""
        title = plan.title
        if plan.event is not None or plan.is_waiting or title.is_correction:
            return plan
        item = _create_item(disclosure, plan.reading)
        for known in self._finder.find_candidates(item, at):
            is_from_articles = not known.has_disclosure
            if is_from_articles and self._finder.is_certain(item, known):
                return replace(plan, event=known.number)
        return plan

    def _find_comparison(
        self, disclosure: Disclosure, at: int
    ) -> "_Comparison | None":
        """같은 일일지 모르는, 아직 공시가 붙지 않은 사건을 모은다."""
        found = self._find_own_source(disclosure)
        if found is None:
            return None
        event, source = found
        item = _create_item(disclosure, source.reading)
        candidates = self._finder.find_candidates(item, at, [event])
        article_events = tuple(
            known for known in candidates if not known.has_disclosure
        )
        return _Comparison(event, item, article_events)

    def _find_own_source(
        self, disclosure: Disclosure
    ) -> tuple[int, EventSource] | None:
        """표를 읽어 만든 사건과 그 근거. 앞 사건을 고치는 정정은 뺀다."""
        connection = self._workspace.connection
        reference = SourceReference(disclosure=disclosure.id)
        title = parse_title(disclosure.title)
        events = find_source_events(connection, reference)
        if title is None or title.is_correction or not events:
            return None
        own = [
            source
            for source in read_event_sources(connection, events[0])
            if source.reference == reference
            and source.read_from == READ_DISCLOSURE
        ]
        return (events[0], own[0]) if own else None

    def _save(
        self,
        disclosure: Disclosure,
        plan: DisclosurePlan,
        known_at: int,
        traded_values: Mapping[int, float],
    ) -> int:
        workspace = self._workspace
        reference = SourceReference(disclosure=disclosure.id)
        source = EventSource(reference, plan.read_from, plan.reading)
        with workspace.open_batch(known_at) as batch:
            event = self._events.save_source(
                batch, plan.event, source, known_at, disclosure.is_live
            ).number
            if plan.contract is not None:
                contract = plan.contract
                self._contracts.save_relations(
                    batch, contract, event, known_at
                )
            if plan.problem is not None:
                save_unresolved(batch, known_at, reference, plan.problem)
            if plan.title.is_trading_halt:
                title, company = plan.title, plan.company
                save_trading_gap(workspace, batch, title, company, known_at)
            save_event_scores(workspace, batch, event, known_at, traded_values)
        return event

    def _merge(
        self,
        lost: int,
        kept: int,
        known_at: int,
        traded_values: Mapping[int, float],
    ) -> None:
        workspace = self._workspace
        with workspace.open_batch(known_at) as batch:
            saved = self._events.merge(batch, lost, kept, known_at)
            if saved.has_new_links:
                save_event_scores(
                    workspace, batch, kept, known_at, traded_values
                )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Comparison:
    """공시의 사건과, 같은 일인지 견줄 기사의 사건들."""

    event: int
    item: NewItem
    article_events: tuple[KnownEvent, ...]


def _create_item(disclosure: Disclosure, reading: Reading) -> NewItem:
    return NewItem(
        reference=SourceReference(disclosure=disclosure.id),
        reading=reading,
        text=format_disclosure(disclosure),
        published_at=disclosure.published_at,
    )
