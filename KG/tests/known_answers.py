"""한 시각에 물을 수 있는 답을 모두 모은다 (검증 1, 2, 10, 17)."""

from dataclasses import replace

from knowledge_graph.graph.edges import (
    COMPANY,
    EVENT,
    ISSUE,
    THEME_NODE,
    Node,
)
from knowledge_graph.graph.event_lookup import find_scores
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.graph.node_details import find_detail
from knowledge_graph.graph.relation_lookup import (
    find_company_themes,
    find_customers,
    find_suppliers,
    find_supply_rows,
    find_theme_members,
)
from knowledge_graph.graph.surroundings import (
    find_surroundings,
    find_versions,
    is_node_known,
)
from knowledge_graph.storage.graph_rows import GraphRows, TableRows
from knowledge_graph.strategies.feed import create_state

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def collect_answers(graph: Graph, at: int) -> dict[str, object]:
    nodes = list_nodes(graph)
    known = [node for node in nodes if is_node_known(graph, node, at)]
    companies = range(len(graph.companies))
    themes = range(len(graph.themes))
    view = LiveView(graph, at)
    return {
        "known": known,
        "surroundings": {
            node: find_surroundings(graph, node, at) for node in known
        },
        "details": {node: find_detail(graph, node, at) for node in known},
        "versions": find_versions(graph, known, at),
        "scores": {
            node: find_scores(graph, node.number, at)
            for node in known
            if node.type == EVENT
        },
        "supply": [find_supply_rows(graph, item, at) for item in companies],
        "suppliers": [find_suppliers(graph, item, at) for item in companies],
        "customers": [find_customers(graph, item, at) for item in companies],
        "members": [find_theme_members(graph, item, at) for item in themes],
        "themes": [find_company_themes(graph, item, at) for item in companies],
        "near": [view.near.find(item) for item in companies],
        "strategy": create_state(graph, at, is_backtest=True).changes,
    }


def list_nodes(graph: Graph) -> list[Node]:
    """회사, 테마, 사건, 이슈 전부. 아직 없던 것도 들어 있다."""
    events = sorted(set(graph.events["event"].tolist()))
    issues = sorted(set(graph.issues["issue"].tolist()))
    return [
        *(Node(COMPANY, place) for place in range(len(graph.companies))),
        *(Node(THEME_NODE, place) for place in range(len(graph.themes))),
        *(Node(EVENT, event) for event in events),
        *(Node(ISSUE, issue) for issue in issues),
    ]


def list_known_moments(graph: Graph) -> list[int]:
    """무엇인가 새로 안 시각 전부."""
    moments = {
        moment
        for table in graph.tables.values()
        for moment in table["known_at"].tolist()
    }
    return sorted(moments)


def cut_rows(rows: GraphRows, at: int) -> GraphRows:
    """`at` 뒤에 안 줄을 버린다. 그때는 DB에 없던 것이다.

    자료가 끊긴 기간은 나중에 알아도 "모름"이라고 답하기로 해서 남긴다.
    """
    tables = {
        name: table if name == "coverage" else _cut_table(table, at)
        for name, table in rows.tables.items()
    }
    return replace(rows, tables=tables)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _cut_table(table: TableRows, at: int) -> TableRows:
    if "known_at" not in table.names:
        return table
    column = table.names.index("known_at")
    kept = [row for row in table.rows if row[column] <= at]
    return TableRows(table.names, kept)
