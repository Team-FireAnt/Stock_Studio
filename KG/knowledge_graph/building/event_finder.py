"""같은 일을 다룬 사건이 이미 있는지 찾는다(명세 5.4) (검증 7, 21, 22).

코드가 후보를 고르고 다른 것이 분명한 것을 뺀다. 남은 것만 AI에게 묻는다.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import partial

from knowledge_graph.building.event_state import combine_sources
from knowledge_graph.building.workspace import Workspace
from knowledge_graph.company_names import simplify_name
from knowledge_graph.graph.event_lookup import (
    find_event,
    find_event_themes,
    find_events_without_subject,
    find_last_published,
    find_subject_events,
)
from knowledge_graph.graph.graph import NOTHING
from knowledge_graph.moments import DAY
from knowledge_graph.reading.amounts import is_same_amount
from knowledge_graph.reading.duplicates import calculate_similarity
from knowledge_graph.reading.question_desk import OpenQuestion, QuestionDesk
from knowledge_graph.reading.questions import SameEventQuestion
from knowledge_graph.reading.source_texts import (
    cut_article,
    cut_disclosure,
    format_article,
    format_disclosure,
)
from knowledge_graph.readings import READ_DISCLOSURE, Reading
from knowledge_graph.storage.event_rows import (
    EventSource,
    SourceReference,
    read_event_sources,
)
from knowledge_graph.storage.source_reader import (
    read_articles,
    read_disclosures,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NewItem:
    """새로 들어온 일. `text`는 AI에게 보여 줄 글이다."""

    reference: SourceReference
    reading: Reading
    text: str
    published_at: int


@dataclass(frozen=True)
class KnownEvent:
    """견줄 사건. `reading`은 붙어 있는 것 전부로 셈한 모습이다."""

    number: int
    reading: Reading
    text: str
    has_disclosure: bool


class EventFinder:
    def __init__(self, workspace: Workspace, desk: QuestionDesk) -> None:
        self._workspace = workspace
        self._desk = desk

    def find_same(
        self, item: NewItem, at: int, excluded: Iterable[int] = ()
    ) -> int | None:
        """AI가 근거를 대고 같다고 한 첫 사건. 없으면 None."""
        for known in self.find_candidates(item, at, excluded):
            if self.is_same(item, known):
                return known.number
        return None

    def is_same(self, item: NewItem, known: KnownEvent) -> bool:
        question = _create_question(item, known)
        return self._desk.is_same_event(question, item.reference)

    def find_open_questions(
        self, item: NewItem, candidates: Iterable[KnownEvent]
    ) -> list[OpenQuestion]:
        """`is_same`으로 물을 것 가운데 아직 답을 모르는 것."""
        questions = [_create_question(item, known) for known in candidates]
        ask = self._desk.is_same_event
        return [
            OpenQuestion(
                question.question_hash, partial(ask, question, item.reference)
            )
            for question in questions
            if self._desk.is_open(question)
        ]

    def is_only_source(self, event: int, reference: SourceReference) -> bool:
        """그 사건에 붙은 것이 이 글과 이 글을 베낀 기사뿐인가."""
        sources = read_event_sources(self._workspace.connection, event)
        return all(source.is_from(reference) for source in sources)

    def find_candidates(
        self, item: NewItem, at: int, excluded: Iterable[int] = ()
    ) -> list[KnownEvent]:
        """비슷한 것부터 정해 둔 수까지만. 다른 것이 분명한 것은 뺀다."""
        parameters = self._workspace.graph.parameters.find(at)
        numbers = self._find_near_events(item, at) - set(excluded)
        known = [
            self._read_known(item, number, at) for number in sorted(numbers)
        ]
        kept = [
            event
            for event in known
            if event is not None and not self._is_other(item, event)
        ]
        kept.sort(key=lambda event: self._find_order(item, event))
        return kept[: parameters.same_event_question_count]

    def is_certain(self, item: NewItem, known: KnownEvent) -> bool:
        """종류, 금액, 상대가 모두 적혀 있고 같다. AI에게 묻지 않아도 된다."""
        first, second = item.reading, known.reading
        return (
            first.kind == second.kind
            and _compare_amounts(first, second) is True
            and self._compare_partners(first, second) is True
        )

    def _find_near_events(self, item: NewItem, at: int) -> set[int]:
        """주인공이 하나라도 같거나, 둘 다 없고 종류가 같은 사건."""
        graph = self._workspace.graph
        window = graph.parameters.find(at).event_window_days * DAY
        first, last = item.published_at - window, item.published_at + window
        if item.reading.subjects:
            found = self._find_subject_events(item.reading, at)
        else:
            found = self._find_events_without_subject(item, first, at)
        near = {
            event
            for event in found
            if first <= (find_last_published(graph, event, at) or 0) <= last
        }
        return near | self._find_dated_events(item.reading, found)

    def _find_subject_events(self, reading: Reading, at: int) -> set[int]:
        graph = self._workspace.graph
        places = [
            graph.companies.find_by_number(name.number)
            for name in reading.subjects
        ]
        return {
            event
            for place in places
            if place is not None
            for event in find_subject_events(graph, place, at)
            if find_event(graph, event, at) is not None
        }

    def _find_events_without_subject(
        self, item: NewItem, first: int, at: int
    ) -> set[int]:
        """테마가 둘 다 적혀 있으면 하나라도 같아야 한다."""
        graph = self._workspace.graph
        kind = graph.event_kinds.find_place(item.reading.kind)
        themes = {
            graph.themes.find_by_number(name.number)
            for name in item.reading.themes
        }
        found = set()
        for event in find_events_without_subject(graph, first, at, at):
            state = find_event(graph, event, at)
            others = set(find_event_themes(graph, event, at))
            is_other_theme = (
                bool(themes) and bool(others) and themes.isdisjoint(others)
            )
            has_same_kind = state is not None and state.kind == kind
            if has_same_kind and not is_other_theme:
                found.add(event)
        return found

    def _find_dated_events(
        self, reading: Reading, events: Iterable[int]
    ) -> set[int]:
        """기간이 지났어도 "지난 20일 맺은 계약"처럼 날짜가 적힌 앞의 일."""
        if reading.happened_on is None or not reading.has_subject:
            return set()
        rows = self._workspace.connection.execute(
            "SELECT event_id FROM ("
            "  SELECT DISTINCT ON (event_id) * FROM 지식.events"
            "  WHERE event_id = ANY(%s) ORDER BY event_id, seq DESC"
            ") AS latest WHERE happened_on = %s AND kind_id = %s",
            [
                list(events),
                reading.happened_on,
                self._workspace.find_event_kind(reading.kind),
            ],
        ).fetchall()
        return {row[0] for row in rows}

    def _read_known(
        self, item: NewItem, number: int, at: int
    ) -> KnownEvent | None:
        """그 사건에 붙은 다른 글로 본 모습. 이 글 하나뿐이면 None이다.

        본문을 다시 읽을 때 제목으로 읽은 자기 자신과 견주지 않는다.
        """
        parameters = self._workspace.graph.parameters.find(at)
        sources = [
            source
            for source in read_event_sources(
                self._workspace.connection, number
            )
            if not source.is_from(item.reference)
        ]
        if not sources:
            return None
        shown = _choose_shown(sources, parameters.same_event_source_count)
        return KnownEvent(
            number=number,
            reading=combine_sources(sources).reading,
            text="\n\n".join(self._read_text(source) for source in shown),
            has_disclosure=any(
                source.reference.disclosure is not None for source in sources
            ),
        )

    def _read_text(self, source: EventSource) -> str:
        connection, reference = self._workspace.connection, source.reference
        read_from = source.read_from
        if reference.disclosure is not None:
            found = read_disclosures(connection, [reference.disclosure])
            return format_disclosure(cut_disclosure(found[0], read_from))
        articles = read_articles(connection, [reference.article or NOTHING])
        return format_article(cut_article(articles[0], read_from))

    def _is_other(self, item: NewItem, known: KnownEvent) -> bool:
        """금액이나 상대가 둘 다 적혀 있는데 다르면 다른 일이다."""
        first, second = item.reading, known.reading
        return (
            _compare_amounts(first, second) is False
            or self._compare_partners(first, second) is False
            or not _has_same_unlisted(first, second)
        )

    def _compare_partners(
        self, first: Reading, second: Reading
    ) -> bool | None:
        """한쪽이라도 적혀 있지 않으면 None."""
        if first.counterparty is None or second.counterparty is None:
            return None
        if first.partners and second.partners:
            return not set(first.partners).isdisjoint(second.partners)
        return simplify_name(first.counterparty) == simplify_name(
            second.counterparty
        )

    def _find_order(
        self, item: NewItem, known: KnownEvent
    ) -> tuple[bool, bool, float, int]:
        first, second = item.reading, known.reading
        is_matching = (
            _compare_amounts(first, second) is True
            or self._compare_partners(first, second) is True
        )
        similarity = calculate_similarity(item.text, known.text)
        return (
            not is_matching,
            first.kind != second.kind,
            -similarity,
            -known.number,
        )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_question(item: NewItem, known: KnownEvent) -> SameEventQuestion:
    return SameEventQuestion(
        new_summary=item.reading.summary,
        new_text=item.text,
        known_summary=known.reading.summary,
        known_text=known.text,
    )


def _compare_amounts(first: Reading, second: Reading) -> bool | None:
    """한쪽이라도 적혀 있지 않거나 통화가 다르면 None."""
    if first.amount is None or second.amount is None:
        return None
    if first.currency != second.currency:
        return None
    return is_same_amount(
        first.amount,
        first.amount_unit or first.amount,
        second.amount,
        second.amount_unit or second.amount,
    )


def _choose_shown(
    sources: Sequence[EventSource], count: int
) -> Sequence[EventSource]:
    """공시를 먼저 보여 주고, 나머지는 마지막 기사들이다."""
    disclosures = [
        source for source in sources if source.read_from == READ_DISCLOSURE
    ]
    articles = [
        source
        for source in sources
        if source.reference.article is not None
        and source.duplicate_of is None
    ]
    shown = [*disclosures[-1:], *reversed(articles)][:count]
    return shown or sources[:1]


def _has_same_unlisted(first: Reading, second: Reading) -> bool:
    """주인공이 우리 목록에 없는 회사뿐이면 그 이름이 겹쳐야 한다."""
    names = {simplify_name(name) for name in first.unlisted_names}
    others = {simplify_name(name) for name in second.unlisted_names}
    if first.subjects or second.subjects or not (names or others):
        return True
    return not names.isdisjoint(others)
