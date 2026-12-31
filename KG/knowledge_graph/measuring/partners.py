"""한 회사와 이어져 있던 회사들(명세 7.1, 7.7) (검증 1).

점수가 아니라 관계 자체를 재는 것이라, 굵기도 탈락했는지도 따지지 않는다.
"""

from collections.abc import Mapping

import numpy as np

from knowledge_graph.graph.graph import Graph
from knowledge_graph.kinds import SAME_CUSTOMER, SUPPLY, THEME

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 관계의 종류나 칸 수처럼, 따로 재는 것마다 회사의 자리
type Groups = Mapping[str, np.ndarray]

ONLY = " 하나뿐"


def find_partners(graph: Graph, company: int, at: int) -> Groups:
    """종류마다, 그 시각에 알려져 있던 상대. 방향은 가리지 않는다."""
    relations = graph.relations
    rows = relations.find_rows("company", company, at)
    kinds = relations["kind"][rows]
    names = graph.relation_kinds.names
    partners = {
        names[kind]: _find_others(graph, company, rows[kinds == kind])
        for kind in np.unique(kinds).tolist()
        if names[kind] != THEME
    }
    partners[THEME] = _find_theme_partners(graph, company, rows, at)
    partners[SAME_CUSTOMER] = _find_rivals(graph, company, at)
    return partners


def add_single_groups(partners: Groups) -> Groups:
    """관계가 그 종류 하나뿐인 상대를 `ONLY`를 붙인 이름으로 더한다."""
    listed = np.concatenate([*partners.values(), _NOBODY])
    companies, counts = np.unique(listed, return_counts=True)
    single = companies[counts == 1]
    only = {
        f"{kind}{ONLY}": np.intersect1d(companies, single)
        for kind, companies in partners.items()
    }
    return {**partners, **only}


def join_groups(groups: Groups) -> np.ndarray:
    """어느 묶음에든 든 회사 전부."""
    return np.unique(np.concatenate([*groups.values(), _NOBODY]))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_NOBODY = np.empty(0, np.int64)


def _find_others(graph: Graph, company: int, rows: np.ndarray) -> np.ndarray:
    relations = graph.relations
    ends = (relations["from_company"][rows], relations["to_company"][rows])
    companies = np.unique(np.concatenate(ends))
    return companies[(companies != company) & (companies >= 0)]


def _find_theme_partners(
    graph: Graph, company: int, rows: np.ndarray, at: int
) -> np.ndarray:
    """테마를 하나라도 함께 가진 회사."""
    relations = graph.relations
    themes = np.unique(relations["to_theme"][rows])
    members = [
        relations["from_company"][relations.find_rows("theme", theme, at)]
        for theme in themes[themes >= 0].tolist()
    ]
    companies = np.unique(np.concatenate([*members, _NOBODY]))
    return companies[companies != company]


def _find_rivals(graph: Graph, company: int, at: int) -> np.ndarray:
    """내 고객사에 함께 파는 회사."""
    customers = _find_traders(graph, company, at, "from_company", "to_company")
    sellers = [
        _find_traders(graph, customer, at, "to_company", "from_company")
        for customer in customers.tolist()
    ]
    companies = np.unique(np.concatenate([*sellers, _NOBODY]))
    return companies[companies != company]


def _find_traders(
    graph: Graph, company: int, at: int, own_side: str, other_side: str
) -> np.ndarray:
    """`own_side`가 그 회사인 공급계약의 상대."""
    relations = graph.relations
    rows = relations.find_rows("company", company, at)
    supply = graph.relation_kinds.find_place(SUPPLY)
    is_chosen = relations["kind"][rows] == supply
    is_chosen &= relations[own_side][rows] == company
    return np.unique(relations[other_side][rows[is_chosen]])
