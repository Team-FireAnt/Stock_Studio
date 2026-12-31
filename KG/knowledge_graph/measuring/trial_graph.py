"""다른 값으로 점수를 내 볼 그래프. 원래 그래프와 `지식`은 그대로 둔다."""

import math
from collections.abc import Mapping
from copy import copy
from dataclasses import replace

from knowledge_graph.disclosures.supply_contract import SupplyStrengths
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.kind_history import KindHistory
from knowledge_graph.parameters import Parameters, fix_parameters
from knowledge_graph.storage.graph_rows import GraphRows, TableRows

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_trial_graph(
    graph: Graph, parameters: Parameters, statuses: Mapping[str, str], at: int
) -> Graph:
    """언제로 물어도 이 값과 상태를 쓴다. 안 준 종류는 `at`의 상태 그대로다."""
    kinds = KindHistory()
    rows = [
        graph.relation_kinds.find_row(place, at)
        for place in range(len(graph.relation_kinds))
    ]
    kinds.add(
        [
            replace(row, status=statuses.get(row.name, row.status), starts_at=0)
            for row in rows
        ]
    )
    trial = copy(graph)
    trial.parameters = fix_parameters(parameters)
    trial.relation_kinds = kinds
    return trial


def change_strengths(
    rows: GraphRows, strengths: Mapping[int, SupplyStrengths]
) -> GraphRows:
    """관계의 줄(seq) 가운데 `strengths`에 있는 것의 굵기만 바꾼다."""
    if not strengths:
        return rows
    table = rows.tables["relations"]
    seq, to_buyer, to_seller = (
        table.names.index(name)
        for name in ("seq", "strength", "strength_back")
    )
    changed = []
    for row in table.rows:
        cells = list(row)
        if row[seq] in strengths:
            cells[to_buyer] = _mark_unknown(strengths[row[seq]].to_buyer)
            cells[to_seller] = _mark_unknown(strengths[row[seq]].to_seller)
        changed.append(tuple(cells))
    relations = TableRows(table.names, changed)
    return replace(rows, tables={**rows.tables, "relations": relations})


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _mark_unknown(strength: float | None) -> float:
    """메모리에 올릴 줄에서는 모르는 굵기가 NaN이다."""
    return math.nan if strength is None else strength
