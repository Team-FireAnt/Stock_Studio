"""가운데에 놓은 것 하나와 바로 이어진 것 전부 (검증 1, 2, 4, 16).

`/graph`와 `/graph/changes`가 이 함수들을 같이 쓴다. 그래야 바뀐 것을 끝까지
적용한 모습이 그 시각에 물은 모습과 같다.
"""

from collections.abc import Collection, Iterable, Sequence

import numpy as np

from knowledge_graph.graph.company_edges import (
    find_relation_edges,
    is_relation_known,
)
from knowledge_graph.graph.coverage import DISCLOSURE, NEWS
from knowledge_graph.graph.edges import (
    COMPANY,
    EVENT,
    ISSUE,
    ISSUE_EDGE,
    NEXT_EDGE,
    RELATED_EDGE,
    SUBJECT_EDGE,
    THEME_NODE,
    Edge,
    Node,
    Surroundings,
)
from knowledge_graph.graph.event_edges import (
    find_event_edges,
    find_issue_edges,
    find_issue_events,
    find_news_edges,
    find_related_news,
)
from knowledge_graph.graph.event_lookup import (
    find_event,
    find_merged_event,
    has_current_scores,
)
from knowledge_graph.graph.graph import NOTHING, Graph
from knowledge_graph.graph.versioned_table import VersionedTable
from knowledge_graph.kinds import THEME

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 회사와 테마가 주인공인 사건과 이슈의 선
NEWS_EDGES = (SUBJECT_EDGE, ISSUE_EDGE)


def list_news_kinds(center: Node) -> tuple[str, ...]:
    """둘레에 보이는 소식의 종류. 연관 점수는 회사에만 있다."""
    is_company = center.type == COMPANY
    return (*NEWS_EDGES, RELATED_EDGE) if is_company else NEWS_EDGES


def find_current_node(graph: Graph, node: Node, at: int) -> Node:
    """다른 사건과 합친 사건이면 남은 사건. 아니면 그대로다."""
    if node.type != EVENT:
        return node
    return Node(EVENT, find_merged_event(graph, node.number, at))


def is_node_known(graph: Graph, node: Node, at: int) -> bool:
    """그 시각에 있는 것으로 알려져 있었는지. 회사와 테마는 늘 안다."""
    if node.type == EVENT:
        return find_event(graph, node.number, at) is not None
    if node.type == ISSUE:
        return bool(find_issue_events(graph, node.number, at))
    return True


def find_surroundings(graph: Graph, center: Node, at: int) -> Surroundings:
    """종류마다 자르지 않은 전부. 없는 종류도 빈 채로 들어 있다."""
    if center.type == EVENT:
        found = find_event_edges(graph, center, at)
        unknown = _find_unknown_scores(graph, center, at)
    elif center.type == ISSUE:
        found, unknown = find_issue_edges(graph, center, at), set()
    else:
        kinds = (
            *_list_relation_kinds(graph, center),
            *list_news_kinds(center),
        )
        found = _find_company_or_theme_edges(graph, center, at, kinds)
        unknown = _find_unknown_kinds(graph, center, kinds, at)
    edges = {
        kind: _sort_edges(graph, center, items)
        for kind, items in found.items()
    }
    return Surroundings(center, edges, frozenset(unknown))


def renew_surroundings(
    graph: Graph, before: Surroundings, at: int, kinds: Collection[str]
) -> Surroundings:
    """회사나 테마의 둘레를 `at`의 것으로 바꾼다.

    `before`의 시각부터 `at`까지 달라질 수 있는 종류를 모두 `kinds`로 준다.
    그 종류만 새로 찾아도 `find_surroundings`와 답이 같다.
    """
    center = before.center
    found = _find_company_or_theme_edges(graph, center, at, kinds)
    renewed = {
        kind: _sort_edges(graph, center, items)
        for kind, items in found.items()
    }
    unknown = _find_unknown_kinds(graph, center, before.edges, at)
    # 종류의 순서는 `before`의 것이 남는다
    edges = {**before.edges, **renewed}
    return Surroundings(center, edges, frozenset(unknown))


def choose_edges(surroundings: Surroundings, limit: int) -> list[Edge]:
    """종류마다 앞에서부터 `limit`개.

    이슈의 차례는 하나 덜 고른다. 그래야 함께 고른 사건끼리만 이어진다.
    """
    is_issue = surroundings.center.type == ISSUE
    return [
        edge
        for kind, edges in surroundings.edges.items()
        for edge in edges[: limit - (is_issue and kind == NEXT_EDGE)]
    ]


def find_nodes(center: Node, edges: Iterable[Edge]) -> list[Node]:
    """선의 양끝. 가운데는 따로 주므로 뺀다. 나온 순서다."""
    nodes = [node for edge in edges for node in (edge.start, edge.end)]
    return [node for node in dict.fromkeys(nodes) if node != center]


def find_versions(
    graph: Graph, nodes: Iterable[Node], at: int
) -> dict[Node, int]:
    """사건과 이슈마다 그때의 이름이 적힌 줄(seq).

    회사와 테마의 이름은 메모리에 있어서 들어 있지 않다.
    """
    rows = find_version_rows(graph, nodes, at)
    return {
        node: int(_get_table(graph, node.type)["seq"][row])
        for node, row in rows.items()
    }


def find_version_rows(
    graph: Graph, nodes: Iterable[Node], at: int
) -> dict[Node, int]:
    """`find_versions`와 같은 줄이 그 표에서 몇 번째인지."""
    named = [node for node in nodes if node.type in (EVENT, ISSUE)]
    found = {}
    for kind in (EVENT, ISSUE):
        table = _get_table(graph, kind)
        numbers = [node.number for node in named if node.type == kind]
        places, rows = table.find_many_rows(
            kind, np.array(numbers, np.int64), at
        )
        # 번호가 가장 큰 줄이 마지막에 남는다
        order = np.argsort(table["seq"][rows], kind="stable")
        for place, row in zip(
            places[order].tolist(), rows[order].tolist(), strict=True
        ):
            found[kind, numbers[place]] = row
    return {
        node: found[node.type, node.number]
        for node in named
        if (node.type, node.number) in found
    }


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_unknown_scores(graph: Graph, center: Node, at: int) -> set[str]:
    """이은 회사가 바뀐 뒤 아직 다시 계산하지 않았으면 모른다."""
    is_scored = has_current_scores(graph, center.number, at)
    return set() if is_scored else {RELATED_EDGE}


def _list_relation_kinds(graph: Graph, center: Node) -> tuple[str, ...]:
    """관계의 종류는 표에 있는 만큼이다. 늘어도 여기는 안 바뀐다."""
    return graph.relation_kinds.names if center.type == COMPANY else (THEME,)


def _find_company_or_theme_edges(
    graph: Graph, center: Node, at: int, kinds: Collection[str]
) -> dict[str, list[Edge]]:
    names = [
        name for name in _list_relation_kinds(graph, center) if name in kinds
    ]
    relations = find_relation_edges(graph, center, at, names) if names else {}
    found = {name: relations.get(name, []) for name in names}
    if any(kind in kinds for kind in NEWS_EDGES):
        found |= find_news_edges(graph, center, at)
    if RELATED_EDGE in kinds:
        found[RELATED_EDGE] = find_related_news(graph, center, at)
    return found


def _find_unknown_kinds(
    graph: Graph, center: Node, kinds: Iterable[str], at: int
) -> set[str]:
    """사건은 뉴스와 공시가 다 있어야 모두 몇 개인지 안다."""
    company = center.number if center.type == COMPANY else NOTHING
    has_events = all(
        graph.coverage.is_known(data, at, company)
        for data in (NEWS, DISCLOSURE)
    )
    return {
        kind
        for kind in kinds
        if not (
            has_events
            if kind in list_news_kinds(center)
            else is_relation_known(graph, center, kind, at)
        )
    }


def _sort_edges(
    graph: Graph, center: Node, edges: Sequence[Edge]
) -> tuple[Edge, ...]:
    """강한 것부터이고, 회사와 테마의 소식은 순서 점수가 높은 것부터다.

    같거나 둘 다 없으면 최근 소식부터다. 늘 같은 순서여야 한다.
    """

    def find_order(edge: Edge) -> tuple[float, int, int, str, int]:
        node = edge.find_other(center)
        value = edge.strength if edge.news_score is None else edge.news_score
        return (
            1.0 if value is None else -value,
            -(edge.latest_at or 0),
            -len(edge.shared),
            _find_code(graph, node),
            -node.number,
        )

    return tuple(sorted(edges, key=find_order))


def _get_table(graph: Graph, kind: str) -> VersionedTable:
    return graph.events if kind == EVENT else graph.issues


def _find_code(graph: Graph, node: Node) -> str:
    """종목코드 순서. 코드가 없는 해외 회사는 뒤로 간다."""
    if node.type == COMPANY:
        return graph.companies[node.number].code or "x"
    if node.type == THEME_NODE:
        return graph.themes[node.number].code
    return ""
