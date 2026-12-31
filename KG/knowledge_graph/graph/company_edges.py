"""회사나 테마와 바로 이어진 관계의 선 (검증 1, 2, 4, 12).

거래가 멈춘 상대는 화면에서만 뺀다(명세 7.2). 탈락한 종류도 사실은 사실이라
화면에는 보인다. 연관 점수에서만 빠진다.
"""

import math
from collections.abc import Collection, Iterable, Mapping

import numpy as np

from knowledge_graph.graph.coverage import (
    DISCLOSURE,
    NEWS,
    OWNERSHIP_DATA,
    PRICE,
    THEME_DATA,
)
from knowledge_graph.graph.edges import COMPANY, THEME_NODE, Edge, Node
from knowledge_graph.graph.graph import NOTHING, Graph
from knowledge_graph.kinds import (
    CO_MENTION,
    CO_MOVEMENT,
    OWNERSHIP,
    SAME_CUSTOMER,
    SUPPLY,
    THEME,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 관계의 종류마다 어느 자료가 있어야 "없음"이라고 말할 수 있는지
RELATION_DATA = {
    SUPPLY: DISCLOSURE,
    SAME_CUSTOMER: DISCLOSURE,
    OWNERSHIP: OWNERSHIP_DATA,
    THEME: THEME_DATA,
    CO_MOVEMENT: PRICE,
    CO_MENTION: NEWS,
}


def find_relation_edges(
    graph: Graph, center: Node, at: int, kinds: Collection[str] | None = None
) -> dict[str, list[Edge]]:
    """종류마다. 자료가 없는 때의 종류는 비어 있다.

    `kinds`를 주면 그 종류만 찾는다.
    """
    rows = graph.relations.find_rows(center.type, center.number, at)
    if kinds is not None:
        rows = _choose_kinds(graph, rows, kinds)
    edges = _create_relation_edges(graph, center, rows, at)
    if center.type == COMPANY and (kinds is None or SAME_CUSTOMER in kinds):
        edges[SAME_CUSTOMER] = _find_same_customer_edges(graph, center, at)
    stopped = graph.trading_gaps.find_stopped(at)
    return {
        kind: [
            edge
            for edge in found
            if not _is_stopped(edge.find_other(center), stopped)
        ]
        for kind, found in edges.items()
        if is_relation_known(graph, center, kind, at)
    }


def is_relation_known(
    graph: Graph, center: Node, kind: str, at: int
) -> bool:
    company = center.number if center.type == COMPANY else NOTHING
    data = RELATION_DATA.get(kind)
    return data is None or graph.coverage.is_known(data, at, company)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_END_COLUMNS = ("kind", "from_company", "to_company", "to_theme")
_SALE_COLUMNS = ("from_company", "to_company", "seq")


def _choose_kinds(
    graph: Graph, rows: np.ndarray, kinds: Collection[str]
) -> np.ndarray:
    names = graph.relation_kinds.names
    places = [place for place, name in enumerate(names) if name in kinds]
    return rows[np.isin(graph.relations["kind"][rows], places)]


def _create_relation_edges(
    graph: Graph, center: Node, rows: np.ndarray, at: int
) -> dict[str, list[Edge]]:
    """한 쌍의 한 방향에 하나다. 계약이 여럿이면 합친다."""
    relations = graph.relations
    names = graph.relation_kinds.names
    ends = (relations[name][rows].tolist() for name in _END_COLUMNS)
    numbers = relations["seq"][rows].tolist()
    strengths = _list_strengths(graph, center, rows)
    groups: dict[tuple[int, ...], list[tuple[int, float]]] = {}
    for *key, number, strength in zip(*ends, numbers, strengths, strict=True):
        groups.setdefault(tuple(key), []).append((number, strength))
    unknown = graph.parameters.find(at).supply_unknown_strength
    edges: dict[str, list[Edge]] = {}
    for (kind, seller, buyer, theme), members in groups.items():
        found = [strength for _, strength in members]
        name = names[kind]
        edge = Edge(
            start=Node(COMPANY, seller),
            end=Node(THEME_NODE, theme) if theme >= 0 else Node(COMPANY, buyer),
            kind=name,
            strength=_combine_strengths(name, found, unknown),
            relation_rows=tuple(number for number, _ in members),
        )
        edges.setdefault(name, []).append(edge)
    return edges


def _list_strengths(
    graph: Graph, center: Node, rows: np.ndarray
) -> list[float]:
    """줄마다, 가운데 것의 소식이 상대에게 가는 방향의 굵기."""
    relations = graph.relations
    is_sent = relations["from_company"][rows] == center.number
    if center.type != COMPANY:
        is_sent = np.zeros(len(rows), bool)
    return np.where(
        is_sent,
        relations["strength"][rows],
        relations["strength_back"][rows],
    ).tolist()


def _combine_strengths(
    kind: str, strengths: Iterable[float], unknown: float
) -> float | None:
    """점수를 셈할 때와 같은 규칙이다. 공급은 더하고 1을 넘지 않는다."""
    known = [value for value in strengths if not math.isnan(value)]
    if kind == SUPPLY:
        return min(1.0, sum(known)) if known else unknown
    return max(known, default=None)


def _find_same_customer_edges(
    graph: Graph, center: Node, at: int
) -> list[Edge]:
    """내 고객사에 함께 파는 회사. 함께 가진 고객사를 모두 적는다."""
    relations = graph.relations
    kind = graph.relation_kinds.find_place(SUPPLY)
    rows = relations.find_rows(COMPANY, center.number, at)
    is_sale = relations["from_company"][rows] == center.number
    is_sale &= relations["kind"][rows] == kind
    customers = np.unique(relations["to_company"][rows[is_sale]])
    places, rows = relations.find_many_rows(COMPANY, customers, at)
    is_sale = relations["to_company"][rows] == customers[places]
    is_sale &= relations["kind"][rows] == kind
    rows = rows[is_sale]
    columns = (relations[name][rows].tolist() for name in _SALE_COLUMNS)
    suppliers: dict[int, dict[int, list[int]]] = {}
    for supplier, customer, number in zip(*columns, strict=True):
        sales = suppliers.setdefault(supplier, {})
        sales.setdefault(customer, []).append(number)
    return [
        _create_same_customer_edge(center, supplier, sales)
        for supplier, sales in suppliers.items()
        if supplier != center.number
    ]


def _create_same_customer_edge(
    center: Node, supplier: int, customers: Mapping[int, Iterable[int]]
) -> Edge:
    """굵기는 없다. 연관 점수에도 넣지 않는다."""
    first, second = sorted((center, Node(COMPANY, supplier)))
    rows = {row for found in customers.values() for row in found}
    return Edge(
        start=first,
        end=second,
        kind=SAME_CUSTOMER,
        relation_rows=tuple(sorted(rows)),
        shared=tuple(Node(COMPANY, item) for item in sorted(customers)),
    )


def _is_stopped(node: Node, stopped: Iterable[int]) -> bool:
    return node.type == COMPANY and node.number in stopped
