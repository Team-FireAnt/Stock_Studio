"""줄을 따라 넣은 그래프가 처음부터 올린 것과 같은지 견준다 (검증 10).

다르면 어디엔가 빠지거나 겹친 줄이 있다. 무엇이 다른지 이름만 알려 주고,
고치지 않는다.
"""

from knowledge_graph.graph.graph import Graph

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def find_differences(first: Graph, second: Graph) -> list[str]:
    """다른 표의 이름. 같으면 비어 있다."""
    second_parts = _list_small_parts(second)
    small = [
        name
        for name, part in _list_small_parts(first).items()
        if part != second_parts[name]
    ]
    large = [
        name
        for name, table in first.tables.items()
        if not table.is_same(second.tables[name])
    ]
    scores = [] if first.scores.is_same(second.scores) else ["scores"]
    return [*small, *large, *scores]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _list_small_parts(graph: Graph) -> dict[str, object]:
    return {
        "last_change": graph.last_change,
        "companies": graph.companies.nodes,
        "themes": graph.themes.nodes,
        "parameters": graph.parameters.values,
        "event_kinds": graph.event_kinds.rows,
        "relation_kinds": graph.relation_kinds.rows,
        "methods": graph.methods,
        "coverage": graph.coverage.history,
        "trading_gaps": graph.trading_gaps.rows,
    }
