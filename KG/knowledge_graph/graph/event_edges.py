"""사건과 이슈에서 나가는 선 (검증 1, 2, 21, 23).

회사를 가운데 두면 사건이 아니라 이슈를 보이고, 어느 이슈에도 없는 사건만
사건으로 보인다(명세 10.2).
"""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace

import numpy as np

from knowledge_graph.graph.edges import (
    COMPANY,
    EVENT,
    ISSUE,
    ISSUE_EDGE,
    MENTIONED_EDGE,
    NEXT_EDGE,
    PART_OF_EDGE,
    RELATED_EDGE,
    SUBJECT_EDGE,
    THEME_NODE,
    Edge,
    Node,
)
from knowledge_graph.graph.event_lookup import (
    find_first_known,
    find_many_first_known,
    find_related_events,
    find_scores,
    has_current_scores,
)
from knowledge_graph.graph.graph import SUBJECT, Graph
from knowledge_graph.graph.news_scores import calculate_news_scores
from knowledge_graph.graph.versioned_table import VersionedTable

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_news_edges(
    graph: Graph, center: Node, at: int
) -> dict[str, list[Edge]]:
    """회사나 테마가 주인공인 이슈와, 이슈에 없는 사건."""
    edges = _find_center_links(graph, center, at)
    events = np.array([edge.start.number for edge in edges], np.int64)
    places, rows = graph.issues.find_many_rows("event", events, at)
    pairs = set(
        zip(places.tolist(), graph.issues["issue"][rows].tolist(), strict=True)
    )
    issues: dict[int, list[Edge]] = {}
    for place, issue in sorted(pairs):
        issues.setdefault(issue, []).append(edges[place])
    grouped = {place for place, _ in pairs}
    return {
        SUBJECT_EDGE: [
            edge for place, edge in enumerate(edges) if place not in grouped
        ],
        ISSUE_EDGE: [
            _create_scored_issue_edge(center, issue, members)
            for issue, members in issues.items()
        ],
    }


def find_related_news(graph: Graph, center: Node, at: int) -> list[Edge]:
    """다른 회사가 주인공이고 이 회사에 연관 점수가 있는 사건.

    `news_min_score`를 넘는 것만이다. 큰 고객사라면 연관 점수가 있는 사건이
    수천 개라서 넘지 못하는 것은 선으로 만들지도 않는다.
    """
    events, strengths = find_related_events(graph, center.number, at)
    scores = calculate_news_scores(graph, events, strengths, at)
    is_shown = scores >= graph.parameters.find(at).news_min_score
    events = events[is_shown]
    return [
        Edge(
            start=Node(EVENT, event),
            end=center,
            kind=RELATED_EDGE,
            strength=strength,
            known_at=known_at,
            latest_at=known_at,
            news_score=score,
        )
        for event, strength, score, known_at in zip(
            events.tolist(),
            strengths[is_shown].tolist(),
            scores[is_shown].tolist(),
            find_many_first_known(graph, events).tolist(),
            strict=True,
        )
        if has_current_scores(graph, event, at)
    ]


def find_event_edges(
    graph: Graph, center: Node, at: int
) -> dict[str, list[Edge]]:
    links = _find_event_links(graph, center.number, at)
    issues = find_event_issues(graph, center.number, at)
    members = [find_issue_events(graph, issue, at) for issue in issues]
    return {
        SUBJECT_EDGE: [edge for edge in links if edge.kind == SUBJECT_EDGE],
        MENTIONED_EDGE: [
            edge for edge in links if edge.kind == MENTIONED_EDGE
        ],
        NEXT_EDGE: [
            edge
            for edge in _create_next_edges(graph, members)
            if center in (edge.start, edge.end)
        ],
        RELATED_EDGE: _find_related_edges(graph, center, at),
        PART_OF_EDGE: [
            _create_part_edge(graph, center.number, issue)
            for issue in issues
        ],
    }


def find_issue_edges(
    graph: Graph, center: Node, at: int
) -> dict[str, list[Edge]]:
    """이슈에 든 사건, 그 차례, 사건의 주인공."""
    events = find_issue_events(graph, center.number, at)
    links = [
        edge for event in events for edge in _find_event_links(graph, event, at)
    ]
    subjects: dict[Node, list[Edge]] = {}
    for edge in links:
        if edge.kind == SUBJECT_EDGE:
            subjects.setdefault(edge.end, []).append(edge)
    return {
        PART_OF_EDGE: [
            _create_part_edge(graph, event, center.number) for event in events
        ],
        NEXT_EDGE: _create_next_edges(graph, [events]),
        ISSUE_EDGE: [
            _create_issue_edge(subject, center.number, edges)
            for subject, edges in subjects.items()
        ],
    }


def find_event_issues(graph: Graph, event: int, at: int) -> list[int]:
    rows = graph.issues.find_rows("event", event, at)
    return np.unique(graph.issues["issue"][rows]).tolist()


def find_issue_events(graph: Graph, issue: int, at: int) -> list[int]:
    """이슈에 든 사건. 시간 순서다."""
    issues = graph.issues
    rows = issues.find_rows("issue", issue, at)
    order = np.argsort(issues["order"][rows], kind="stable")
    return issues["event"][rows[order]].tolist()


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_center_links(graph: Graph, center: Node, at: int) -> list[Edge]:
    """그 회사나 테마가 주인공인 사건으로 가는 선. 사건 번호 순서다.

    사건이 수백 개인 회사가 있어서 사건마다 따로 찾지 않는다.
    """
    links = graph.event_links
    history = links.find_all_rows(center.type, center.number)
    rows = links.keep_valid(history, at)
    rows = rows[links["role"][rows] == SUBJECT]
    link_rows: dict[int, list[int]] = {}
    for event, seq in _list_pairs(links, "event", "seq", rows):
        link_rows.setdefault(event, []).append(seq)
    # 처음 이은 시각은 지금은 쓰지 않는 줄까지 보고 찾는다
    linked_at: dict[int, int] = {}
    for event, known_at in _list_pairs(links, "event", "known_at", history):
        linked_at[event] = min(known_at, linked_at.get(event, known_at))
    events = np.array(sorted(link_rows), np.int64)
    known_places, _ = graph.events.find_many_rows("event", events, at)
    events = events[np.unique(known_places)]
    first_known = find_many_first_known(graph, events)
    # 주인공의 연관 점수는 늘 1이다(명세 8.1)
    scores = calculate_news_scores(graph, events, np.ones(len(events)), at)
    return [
        Edge(
            start=Node(EVENT, event),
            end=center,
            kind=SUBJECT_EDGE,
            known_at=linked_at[event],
            latest_at=latest_at,
            link_rows=tuple(link_rows[event]),
            news_score=score,
        )
        for event, latest_at, score in zip(
            events.tolist(),
            first_known.tolist(),
            scores.tolist(),
            strict=True,
        )
    ]


def _list_pairs(
    table: VersionedTable, first: str, second: str, rows: np.ndarray
) -> Iterator[tuple[int, int]]:
    """줄마다 두 칸의 값."""
    return zip(
        table[first][rows].tolist(), table[second][rows].tolist(), strict=True
    )


def _create_scored_issue_edge(
    center: Node, issue: int, members: Sequence[Edge]
) -> Edge:
    """이슈의 점수는 그 안에서 가장 큰 소식의 것이다.

    기사를 모두 더하면 작은 일이 오래 이어진 이슈가 늘 앞에 온다.
    """
    edge = _create_issue_edge(center, issue, members)
    scores = [member.news_score or 0.0 for member in members]
    return replace(edge, news_score=max(scores))


def _find_event_links(graph: Graph, event: int, at: int) -> list[Edge]:
    """사건에서 회사와 테마로 가는 선. 주인공이 이름만 나온 것을 이긴다."""
    links = graph.event_links
    groups: dict[Node, list[int]] = {}
    for row in links.find_rows("event", event, at).tolist():
        company = int(links["company"][row])
        target = (
            Node(COMPANY, company)
            if company >= 0
            else Node(THEME_NODE, int(links["theme"][row]))
        )
        groups.setdefault(target, []).append(row)
    return [
        _create_link_edge(graph, event, target, rows)
        for target, rows in groups.items()
    ]


def _create_link_edge(
    graph: Graph, event: int, target: Node, rows: Sequence[int]
) -> Edge:
    """처음 이은 시각은 지금은 쓰지 않는 줄까지 보고 찾는다."""
    links = graph.event_links
    subject_rows = [row for row in rows if links["role"][row] == SUBJECT]
    column = "company" if target.type == COMPANY else "theme"
    history = links.find_all_rows("event", event)
    history = history[links[column][history] == target.number]
    return Edge(
        start=Node(EVENT, event),
        end=target,
        kind=SUBJECT_EDGE if subject_rows else MENTIONED_EDGE,
        known_at=int(links["known_at"][history].min()),
        latest_at=find_first_known(graph, event),
        link_rows=tuple(links["seq"][subject_rows or list(rows)].tolist()),
    )


def _create_issue_edge(
    subject: Node, issue: int, edges: Sequence[Edge]
) -> Edge:
    """근거는 가장 최근 사건의 것이다."""
    latest = max(edges, key=lambda edge: (edge.latest_at, edge.start))
    return Edge(
        start=subject,
        end=Node(ISSUE, issue),
        kind=ISSUE_EDGE,
        known_at=min(edge.known_at or 0 for edge in edges),
        latest_at=latest.latest_at,
        link_rows=latest.link_rows,
    )


def _create_next_edges(
    graph: Graph, issues: Iterable[Sequence[int]]
) -> list[Edge]:
    """앞 사건에서 다음 사건으로. 두 이슈에 함께 있어도 선은 하나다."""
    pairs = {
        pair
        for events in issues
        for pair in zip(events, events[1:], strict=False)
    }
    return [
        Edge(
            start=Node(EVENT, earlier),
            end=Node(EVENT, later),
            kind=NEXT_EDGE,
            known_at=find_first_known(graph, later),
            latest_at=find_first_known(graph, later),
        )
        for earlier, later in sorted(pairs)
    ]


def _find_related_edges(graph: Graph, center: Node, at: int) -> list[Edge]:
    """주인공은 다른 선으로 이미 이어져 있어서 뺀다."""
    return [
        Edge(
            start=center,
            end=Node(COMPANY, item.company),
            kind=RELATED_EDGE,
            strength=item.score,
            known_at=find_first_known(graph, center.number),
        )
        for item in find_scores(graph, center.number, at)
        if item.rank_without_subject is not None
    ]


def _create_part_edge(graph: Graph, event: int, issue: int) -> Edge:
    issues = graph.issues
    history = issues.find_all_rows("issue", issue)
    history = history[issues["event"][history] == event]
    return Edge(
        start=Node(EVENT, event),
        end=Node(ISSUE, issue),
        kind=PART_OF_EDGE,
        known_at=int(issues["known_at"][history].min()),
        latest_at=find_first_known(graph, event),
    )
