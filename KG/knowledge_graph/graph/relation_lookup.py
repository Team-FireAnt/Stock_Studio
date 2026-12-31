"""바로 이어진 것을 찾는다 (검증 1, 2, 4).

모르면 None, 찾아봤는데 없으면 빈 목록이다.
"""

from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.coverage import DISCLOSURE, THEME_DATA
from knowledge_graph.graph.graph import Graph
from knowledge_graph.kinds import SUPPLY
from knowledge_graph.moments import FOREVER

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SupplyRow:
    """살아 있는 계약 한 줄. `seq`로 DB에서 글자를 찾는다."""

    seq: int
    relation: int
    seller: int
    buyer: int


@dataclass(frozen=True)
class SupplySnapshot:
    """`known_at`부터 다음 것 전까지의 공급사와 고객사의 자리."""

    known_at: int
    suppliers: tuple[int, ...] | None
    customers: tuple[int, ...] | None


def find_supply_rows(
    graph: Graph, company: int | None, at: int
) -> list[SupplyRow] | None:
    """그 회사가 팔거나 사는 계약. 먼저 안 것부터다."""
    rows = _find_known_rows(graph, company, at)
    if rows is None:
        return None
    names = ("seq", "relation", "from_company", "to_company")
    columns = [graph.relations[name][rows].tolist() for name in names]
    return [SupplyRow(*values) for values in zip(*columns, strict=True)]


def find_suppliers(
    graph: Graph, company: int | None, at: int
) -> list[int] | None:
    return _find_partners(graph, company, at, "to_company", "from_company")


def find_customers(
    graph: Graph, company: int | None, at: int
) -> list[int] | None:
    return _find_partners(graph, company, at, "from_company", "to_company")


def find_supply_history(
    graph: Graph, company: int | None, first: int, last: int
) -> list[SupplySnapshot]:
    """`first` 때의 모습이 첫 줄이고, 그 뒤로는 달라질 때마다 한 줄이다."""
    history: list[SupplySnapshot] = []
    for moment in _find_supply_moments(graph, company, first, last):
        snapshot = SupplySnapshot(
            known_at=moment,
            suppliers=_freeze(find_suppliers(graph, company, moment)),
            customers=_freeze(find_customers(graph, company, moment)),
        )
        if not history or _has_changed(history[-1], snapshot):
            history.append(snapshot)
    return history


def find_linked_pairs(
    graph: Graph, kind: str, at: int
) -> dict[tuple[int, int], int]:
    """그 종류로 이어진 짝마다 관계의 번호. 방향이 없는 종류에 쓴다."""
    relations = graph.relations
    rows = _find_all_kind_rows(graph, kind, at)
    pairs = zip(
        relations["from_company"][rows].tolist(),
        relations["to_company"][rows].tolist(),
        strict=True,
    )
    numbers = relations["relation"][rows].tolist()
    return dict(zip(pairs, numbers, strict=True))


def find_supply_pairs(graph: Graph, at: int) -> np.ndarray:
    """어느 쪽이 팔든 공급 관계가 있는 짝만 참인 표."""
    relations = graph.relations
    rows = _find_all_kind_rows(graph, SUPPLY, at)
    sellers = relations["from_company"][rows]
    buyers = relations["to_company"][rows]
    count = len(graph.companies)
    is_supplied = np.zeros((count, count), bool)
    is_supplied[sellers, buyers] = True
    is_supplied[buyers, sellers] = True
    return is_supplied


def find_theme_members(
    graph: Graph, theme: int, at: int
) -> list[int] | None:
    if not graph.coverage.is_known(THEME_DATA, at):
        return None
    rows = graph.relations.find_rows("theme", theme, at)
    return sorted(graph.relations["from_company"][rows].tolist())


def find_company_themes(
    graph: Graph, company: int | None, at: int
) -> list[int] | None:
    if company is None or not graph.coverage.is_known(THEME_DATA, at):
        return None
    rows = graph.relations.find_rows("company", company, at)
    themes = graph.relations["to_theme"][rows]
    return sorted(themes[themes >= 0].tolist())


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_known_rows(
    graph: Graph, company: int | None, at: int
) -> np.ndarray | None:
    """그 회사가 팔거나 사는 계약의 줄. 모르면 None이다."""
    if company is None or not graph.coverage.is_known(DISCLOSURE, at):
        return None
    rows = graph.relations.find_rows("company", company, at)
    return _keep_supply(graph, rows)


def _keep_supply(graph: Graph, rows: np.ndarray) -> np.ndarray:
    place = graph.relation_kinds.find_place(SUPPLY)
    return rows[graph.relations["kind"][rows] == place]


def _find_partners(
    graph: Graph, company: int | None, at: int, own_end: str, other_end: str
) -> list[int] | None:
    """그 회사가 `own_end`에 있는 계약의 상대.

    계약마다 `SupplyRow`를 만들지 않는다. 납품사가 수백 곳인 회사는 그것을
    만드는 데 시간의 대부분이 든다.
    """
    rows = _find_known_rows(graph, company, at)
    if rows is None:
        return None
    relations = graph.relations
    rows = rows[relations[own_end][rows] == company]
    return sorted(set(relations[other_end][rows].tolist()))


def _find_all_kind_rows(graph: Graph, kind: str, at: int) -> np.ndarray:
    relations = graph.relations
    place = graph.relation_kinds.find_place(kind)
    rows = np.flatnonzero(relations["kind"] == place)
    return relations.keep_valid(rows, at)


def _find_supply_moments(
    graph: Graph, company: int | None, first: int, last: int
) -> list[int]:
    """답이 달라질 수 있는 시각. 계약의 처음과 끝, 자료의 처음과 끝이다."""
    moments = set(graph.coverage.find_boundaries(DISCLOSURE))
    if company is not None:
        rows = graph.relations.find_all_rows("company", company)
        rows = _keep_supply(graph, rows)
        moments |= set(graph.relations["valid_from"][rows].tolist())
        moments |= set(graph.relations["valid_until"][rows].tolist())
    later = {moment for moment in moments if first < moment <= last}
    return [first, *sorted(later - {FOREVER})]


def _freeze(places: list[int] | None) -> tuple[int, ...] | None:
    return None if places is None else tuple(places)


def _has_changed(before: SupplySnapshot, after: SupplySnapshot) -> bool:
    return (before.suppliers, before.customers) != (
        after.suppliers,
        after.customers,
    )
