"""가운데 것의 둘레가 바뀔 수 있는 시각을 찾는다 (검증 16, 20).

모자라면 바뀐 것을 놓치고, 남으면 느려진다. 그 시각마다 둘레를 새로 찾기
때문이다. 그래서 둘레를 만들 때 보는 줄(`surroundings.py`)의 시각만, 어느
종류의 선이 달라질 수 있는지와 함께 넣는다.
"""

from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.company_edges import RELATION_DATA
from knowledge_graph.graph.edges import (
    COMPANY,
    EVENT,
    ISSUE,
    RELATED_EDGE,
    THEME_NODE,
    Node,
)
from knowledge_graph.graph.event_lookup import find_company_scores
from knowledge_graph.graph.graph import NOTHING, SUBJECT, Graph
from knowledge_graph.graph.news_scores import can_be_shown
from knowledge_graph.graph.surroundings import NEWS_EDGES, list_news_kinds
from knowledge_graph.graph.versioned_table import VersionedTable
from knowledge_graph.kinds import SAME_CUSTOMER, SUPPLY
from knowledge_graph.moments import FOREVER

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ChangeMoment:
    """`no`는 그때까지 안 줄 가운데 가장 큰 번호(seq)다.

    `kinds`는 그때 달라질 수 있는 선의 종류다. 가운데가 사건이나 이슈면
    종류를 나누지 않아서 비어 있다.
    """

    at: int
    no: int
    kinds: frozenset[str]


def find_change_moments(
    graph: Graph, center: Node, first: int, last: int
) -> list[ChangeMoment]:
    """`first`보다 뒤이고 `last`까지. 시각 순서다."""
    marks = _Marks(first, last)
    if center.type in (COMPANY, THEME_NODE):
        _add_relations(graph, center, marks)
        _add_center_events(graph, center, marks)
    if center.type == COMPANY:
        _add_related_events(graph, center.number, marks)
    _add_events(graph, center, marks)
    kinds = (*graph.relation_kinds.names, *list_news_kinds(center))
    marks.add_moments(_find_rule_moments(graph, center, first), kinds)
    return marks.create_moments()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


class _Marks:
    """둘레를 새로 볼 시각과, 줄마다 언제 안 몇 번 줄인지."""

    def __init__(self, first: int, last: int) -> None:
        self.first, self.last = first, last
        self._kinds: dict[int, set[str]] = {}
        self._known_at = [np.empty(0, np.int64)]
        self._numbers = [np.empty(0, np.int64)]

    def add_moments(
        self, moments: Sequence[int] | np.ndarray, kinds: Collection[str]
    ) -> None:
        found = np.unique(np.array(moments, np.int64))
        found = found[(self.first < found) & (found <= self.last)]
        for at in found.tolist():
            self._kinds.setdefault(at, set()).update(kinds)

    def add_periods(
        self, table: VersionedTable, rows: np.ndarray, kinds: Collection[str]
    ) -> None:
        """줄이 답이 되는 때와 끝나는 때. 답인 적이 없는 줄은 뺀다."""
        valid_from = table["valid_from"][rows]
        valid_until = table["valid_until"][rows]
        is_shown = valid_from < valid_until
        self.add_moments(valid_from[is_shown], kinds)
        self.add_moments(valid_until[is_shown], kinds)

    def add_numbers(
        self, known_at: Sequence[int], numbers: Sequence[int]
    ) -> None:
        self._known_at.append(np.array(known_at, np.int64))
        self._numbers.append(np.array(numbers, np.int64))

    def create_moments(self) -> list[ChangeMoment]:
        moments = sorted(self._kinds)
        known_at = np.concatenate(self._known_at)
        order = np.argsort(known_at)
        numbers = np.concatenate(self._numbers)[order]
        largest = np.maximum.accumulate(np.append(0, numbers))
        places = np.searchsorted(known_at[order], moments, side="right")
        return [
            ChangeMoment(at, no, frozenset(self._kinds[at]))
            for at, no in zip(moments, largest[places].tolist(), strict=True)
        ]


def _add_relations(graph: Graph, center: Node, marks: _Marks) -> None:
    relations = graph.relations
    rows = relations.find_all_rows(center.type, center.number)
    kinds = relations["kind"][rows]
    for place, name in enumerate(graph.relation_kinds.names):
        names = (SUPPLY, SAME_CUSTOMER) if name == SUPPLY else (name,)
        marks.add_periods(relations, rows[kinds == place], names)
    if center.type == COMPANY:
        others = _find_partner_rows(graph, center.number, rows)
        sales = _find_shared_sales(graph, rows, others, marks)
        marks.add_periods(relations, sales, (SAME_CUSTOMER,))
        rows = np.concatenate((rows, others))
    marks.add_numbers(relations["known_at"][rows], relations["seq"][rows])
    ends = [relations[name][rows] for name in ("from_company", "to_company")]
    neighbors = set(np.unique(np.concatenate(ends)).tolist())
    for gap in graph.trading_gaps.find_history(neighbors):
        moments = (gap.known_at, gap.stopped_at, gap.resumed_at)
        marks.add_moments(
            [max(gap.known_at, moment) for moment in moments],
            graph.relation_kinds.names,
        )
        marks.add_numbers([gap.known_at], [gap.seq])


def _find_partner_rows(
    graph: Graph, company: int, rows: np.ndarray
) -> np.ndarray:
    """그 회사에서 선이 나간 적이 있는 회사들의 줄 전부."""
    partners = np.unique(graph.relations["to_company"][rows])
    partners = partners[(partners != NOTHING) & (partners != company)]
    return graph.relations.find_many_all_rows(COMPANY, partners)[1]


def _find_shared_sales(
    graph: Graph, rows: np.ndarray, others: np.ndarray, marks: _Marks
) -> np.ndarray:
    """그 기간의 내 고객사가 맺은 계약.

    같은 고객사는 내 고객사의 다른 공급사가 바뀌어도 달라진다. 예전에만
    팔던 고객사의 계약까지 보면 남는 시각이 대부분이 된다.
    """
    relations = graph.relations
    kind = graph.relation_kinds.find_place(SUPPLY)
    is_open = relations["kind"][rows] == kind
    is_open &= relations["valid_from"][rows] <= marks.last
    is_open &= relations["valid_until"][rows] > marks.first
    customers = np.unique(relations["to_company"][rows[is_open]])
    sales = others[relations["kind"][others] == kind]
    return sales[np.isin(relations["to_company"][sales], customers)]


def _add_center_events(graph: Graph, center: Node, marks: _Marks) -> None:
    """회사나 테마의 둘레에는 주인공인 사건과 그 이슈만 보인다."""
    links, issues = graph.event_links, graph.issues
    rows = links.find_all_rows(center.type, center.number)
    rows = rows[links["role"][rows] == SUBJECT]
    marks.add_periods(links, rows, NEWS_EDGES)
    events = np.unique(links["event"][rows])
    _, rows = graph.events.find_many_all_rows(EVENT, events)
    marks.add_periods(graph.events, rows, NEWS_EDGES)
    # 기사가 붙으면 순서가 바뀐다
    _, rows = graph.event_sources.find_many_all_rows(EVENT, events)
    marks.add_periods(graph.event_sources, rows, NEWS_EDGES)
    # 이슈의 이름은 다른 회사의 사건이 들어와도 바뀔 수 있다
    rows = _find_issue_rows(graph, events)
    marks.add_periods(issues, rows, NEWS_EDGES)


def _add_related_events(graph: Graph, company: int, marks: _Marks) -> None:
    """연관된 소식은 점수, 이은 회사, 붙은 글이 바뀔 때 달라진다."""
    events = _find_related_events(graph, company, marks)
    for table in (
        graph.events,
        graph.event_sources,
        graph.event_links,
        graph.score_batches,
    ):
        rows = table.find_many_all_rows(EVENT, events)[1]
        marks.add_periods(table, rows, (RELATED_EDGE,))
        marks.add_numbers(table["known_at"][rows], table["seq"][rows])


def _find_related_events(
    graph: Graph, company: int, marks: _Marks
) -> np.ndarray:
    """그 기간에 한 번이라도 보일 수 있는 사건만."""
    entries, rows = find_company_scores(graph, company)
    batches = graph.score_batches
    is_open = batches["valid_from"][rows] <= marks.last
    is_open &= batches["valid_until"][rows] > marks.first
    entries, rows = entries[is_open], rows[is_open]
    starts, start = [marks.first], marks.first
    while (start := graph.parameters.find_next_start(start)) <= marks.last:
        starts.append(start)
    relatedness = graph.scores["score"][entries]
    is_shown = np.zeros(len(entries), bool)
    for at in starts:
        is_shown |= can_be_shown(graph.parameters.find(at), relatedness)
    return np.unique(batches["event"][rows[is_shown]]).astype(np.int64)


def _find_issue_rows(graph: Graph, events: np.ndarray) -> np.ndarray:
    """그 사건들이 든 적이 있는 이슈의 줄 전부."""
    issues = graph.issues
    _, rows = issues.find_many_all_rows(EVENT, events)
    numbers = np.unique(issues["issue"][rows])
    return issues.find_many_all_rows(ISSUE, numbers)[1]


def _add_events(graph: Graph, center: Node, marks: _Marks) -> None:
    """가운데와 이어진 사건과, 그 사건이 든 이슈의 다른 사건."""
    events = _find_events(graph, center)
    issue_rows = _find_issue_rows(graph, events)
    events = np.union1d(events, graph.issues["event"][issue_rows])
    found = [(graph.issues, issue_rows)]
    for table in (graph.events, graph.event_links, graph.score_batches):
        found.append((table, table.find_many_all_rows(EVENT, events)[1]))
    for table, rows in found:
        marks.add_numbers(table["known_at"][rows], table["seq"][rows])
        if center.type in (EVENT, ISSUE):
            marks.add_periods(table, rows, ())


def _find_events(graph: Graph, center: Node) -> np.ndarray:
    """한 번이라도 이어진 적이 있는 사건."""
    if center.type == EVENT:
        return np.unique(list(_list_merged(graph, center.number)))
    table = graph.issues if center.type == ISSUE else graph.event_links
    rows = table.find_all_rows(center.type, center.number)
    return np.unique(table["event"][rows])


def _list_merged(graph: Graph, event: int) -> Iterator[int]:
    """그 사건과, 합치고 남은 사건."""
    yield event
    events = graph.events
    rows = events.find_all_rows("event", event)
    for kept in set(events["merged_into"][rows].tolist()) - {NOTHING}:
        yield from _list_merged(graph, kept)


def _find_rule_moments(graph: Graph, center: Node, first: int) -> list[int]:
    """자료를 알고 모르고와 파라미터가 바뀌는 시각."""
    company = center.number if center.type == COMPANY else NOTHING
    moments = [
        moment
        for data in set(RELATION_DATA.values())
        for moment in graph.coverage.find_boundaries(data, company)
    ]
    start = graph.parameters.find_next_start(first)
    while start < FOREVER:
        moments.append(start)
        start = graph.parameters.find_next_start(start)
    return moments
