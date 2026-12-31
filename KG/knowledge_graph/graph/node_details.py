"""가운데에 놓은 것의 설명 가운데 메모리만으로 알 수 있는 것(명세 10.2).

글자와 주가는 여기서 읽지 않는다 (검증 1, 4, 9, 23, 25).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from knowledge_graph.errors import GraphError
from knowledge_graph.graph.coverage import DISCLOSURE, NEWS
from knowledge_graph.graph.edges import EVENT, ISSUE, THEME_NODE, Node
from knowledge_graph.graph.event_edges import find_issue_events
from knowledge_graph.graph.event_lookup import (
    EventState,
    find_event,
    find_first_known,
    find_last_published,
    find_many_first_known,
    find_subject_events,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.relation_lookup import find_theme_members
from knowledge_graph.moments import DAY, find_day, find_day_start
from knowledge_graph.scores.attention import (
    count_articles,
    count_articles_by_day,
    find_event_ratio,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CompanyDetail:
    recent_event_count: int | None


@dataclass(frozen=True)
class IssueDetail:
    """`articles_by_day`는 기사를 받지 않던 날이면 None이다."""

    started_at: int
    last_news_at: int
    articles_by_day: Mapping[date, int | None]


@dataclass(frozen=True)
class EventDetail:
    """`source_rows`는 최근 것부터 늘어놓은 기사와 공시의 줄(seq)이다."""

    state: EventState
    kind: str
    known_at: int
    article_count: int
    usual_ratio: float | None
    source_rows: Sequence[int]


@dataclass(frozen=True)
class ThemeDetail:
    """`members`는 속한 회사의 자리다. 자료가 없던 때면 None이다."""

    source: str
    members: Sequence[int] | None


type Detail = CompanyDetail | IssueDetail | EventDetail | ThemeDetail


def find_detail(graph: Graph, center: Node, at: int) -> Detail:
    """그 시각에 있던 것이어야 한다."""
    if center.type == EVENT:
        return _create_event_detail(graph, center.number, at)
    if center.type == ISSUE:
        return _create_issue_detail(graph, center.number, at)
    if center.type == THEME_NODE:
        theme = graph.themes[center.number]
        members = find_theme_members(graph, center.number, at)
        return ThemeDetail(theme.source, members)
    return CompanyDetail(_count_recent_events(graph, center.number, at))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_event_detail(graph: Graph, event: int, at: int) -> EventDetail:
    state = find_event(graph, event, at)
    if state is None:
        raise GraphError(f"event {event}: expected it to be known at {at}")
    return EventDetail(
        state=state,
        kind=graph.event_kinds.find_row(state.kind, at).name,
        known_at=find_first_known(graph, event),
        article_count=count_articles(graph, [event], at),
        usual_ratio=find_event_ratio(graph, event, at),
        source_rows=_find_source_rows(graph, event, at),
    )


def _find_source_rows(graph: Graph, event: int, at: int) -> list[int]:
    """베낀 기사는 기사 수에 없으므로 목록에도 넣지 않는다."""
    sources = graph.event_sources
    rows = sources.find_rows("event", event, at)
    rows = rows[sources["origin"][rows] == sources["source"][rows]]
    order = np.lexsort((-sources["seq"][rows], -sources["published_at"][rows]))
    count = graph.parameters.find(at).screen_source_count
    return sources["seq"][rows[order[:count]]].tolist()


def _create_issue_detail(graph: Graph, issue: int, at: int) -> IssueDetail:
    events = find_issue_events(graph, issue, at)
    started_at = min(find_first_known(graph, event) for event in events)
    published = [find_last_published(graph, event, at) for event in events]
    last_news_at = max(moment or started_at for moment in published)
    days = _count_every_day(graph, events, started_at, last_news_at, at)
    return IssueDetail(started_at, last_news_at, days)


def _count_every_day(
    graph: Graph, events: list[int], first: int, last: int, at: int
) -> dict[date, int | None]:
    """기사가 없던 날은 0, 기사를 받지 않던 날은 None이다."""
    counts = count_articles_by_day(graph, events, at)
    first_day = min([find_day(first), *counts])
    day_count = (find_day(last) - first_day).days + 1
    days = [first_day + timedelta(days=i) for i in range(day_count)]
    return {
        day: counts.get(day, 0 if _has_news(graph, day, at) else None)
        for day in days
    }


def _has_news(graph: Graph, day: date, at: int) -> bool:
    start = find_day_start(day)
    share = graph.coverage.measure_share(NEWS, start, min(start + DAY, at))
    return share > 0


def _count_recent_events(graph: Graph, company: int, at: int) -> int | None:
    """세는 기간에 뉴스와 공시를 받고 있었을 때만 센다."""
    parameters = graph.parameters.find(at)
    first = at - parameters.recent_event_days * DAY
    for data in (NEWS, DISCLOSURE):
        share = graph.coverage.measure_share(data, first, at, company)
        is_open = graph.coverage.is_known(data, at, company)
        if not is_open or share < parameters.attention_min_coverage:
            return None
    events = np.array(find_subject_events(graph, company, at), np.int64)
    return int((find_many_first_known(graph, events) > first).sum())
