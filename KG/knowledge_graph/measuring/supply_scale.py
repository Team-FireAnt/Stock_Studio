"""공급 선의 굵기 기준을 다른 값으로 매겨 본다(명세 13.1).

적혀 있는 굵기는 1에서 잘려 있어 다른 기준으로 바꿀 수 없다. 그 줄을 만든
공시를 다시 읽어 셈한다.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from psycopg import Connection

from knowledge_graph.disclosures.supply_contract import (
    ContractTerms,
    calculate_strengths,
    parse_contract,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.kinds import SUPPLY
from knowledge_graph.measuring.trial_graph import change_strengths
from knowledge_graph.storage.graph_rows import GraphRows
from knowledge_graph.storage.source_reader import read_disclosures


@dataclass(frozen=True)
class SupplyLine:
    """공급 관계의 줄 하나를 만든 계약."""

    terms: ContractTerms
    is_only_buyer: bool


def read_supply_lines(connection: Connection) -> dict[int, SupplyLine]:
    """줄의 번호(seq)마다. 끝났다고 적은 줄은 답에 쓰이지 않아 뺀다."""
    rows = connection.execute(
        "SELECT r.seq, r.disclosure_id, b.count = 1 "
        "FROM 지식.relations r "
        "JOIN 지식.relation_kinds k ON k.id = r.kind_id AND k.seq = k.id "
        "JOIN (SELECT disclosure_id, count(DISTINCT relation_id) AS count "
        "      FROM 지식.relations WHERE status = 'active' "
        "      GROUP BY disclosure_id) b USING (disclosure_id) "
        "WHERE k.name = %s AND r.status = 'active' ORDER BY r.seq",
        [SUPPLY],
    ).fetchall()
    ids = sorted({disclosure for _, disclosure, _ in rows})
    terms = {
        disclosure.id: parse_contract(disclosure)
        for disclosure in read_disclosures(connection, ids)
    }
    return {
        seq: SupplyLine(terms[disclosure], is_only_buyer)
        for seq, disclosure, is_only_buyer in rows
    }


def create_scale_graph(
    rows: GraphRows, lines: Mapping[int, SupplyLine], scale: float
) -> Graph:
    """처음부터 이 기준으로 매겼으면 되었을 그래프."""
    strengths = {
        seq: calculate_strengths(line.terms, scale, line.is_only_buyer)
        for seq, line in lines.items()
    }
    graph = Graph()
    graph.load(change_strengths(rows, strengths))
    return graph


def choose_scale(
    practice: Mapping[float, float], mock: Mapping[float, float], now: float
) -> float:
    """연습에서 가장 많이 맞힌 기준. 지금 것보다 나을 때만 바꾼다.

    연습에서는 더 많이 맞히고 모의고사에서도 덜 맞히지 않아야 한다. 비기면
    지금 것에 가까운 쪽이다.
    """
    best = max(practice, key=lambda scale: (practice[scale], -abs(scale - now)))
    is_better = practice[best] > practice[now] and mock[best] >= mock[now]
    return best if is_better else now
