"""종목마다 공급사 목록이 바뀌는 시각을 찾는다. (검증 3, 9, 10)"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from knowledge_graph.supply.contract_period import (
    KOREA_TIME,
    ContractPeriod,
    calculate_hidden_at,
)
from knowledge_graph.supply.errors import SupplyError
from knowledge_graph.supply.relation import Relation
from knowledge_graph.supply.relation_view import find_visible_relations

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SupplierSnapshot:
    """known_at부터 다음 줄이 나올 때까지의 공급사 목록."""

    leader: str
    known_at: datetime
    suppliers: tuple[str, ...]


def create_supplier_timeline(
    relations: Iterable[Relation],
    stock_codes: Iterable[str],
    data_start: date,
) -> list[SupplierSnapshot]:
    """stock_codes의 모든 종목에 data_start 0시의 첫 줄이 생긴다.

    계약이 끝나는 것도 목록이 바뀌는 일이라 앞으로 올 시각의 줄도 나온다.
    relations는 저장한 순서여야 한다.
    """
    groups = _group_by_buyer(relations)
    leaders = sorted(set(stock_codes))
    unknown = groups.keys() - set(leaders)
    if unknown:
        raise SupplyError(
            f"timeline: expected buyers in the company list"
            f" but got {sorted(unknown)}"
        )
    start = datetime.combine(data_start, time(), KOREA_TIME)
    return [
        snapshot
        for leader in leaders
        for snapshot in _create_leader_timeline(
            leader, groups.get(leader, []), start
        )
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _group_by_buyer(
    relations: Iterable[Relation],
) -> dict[str, list[Relation]]:
    groups: dict[str, list[Relation]] = defaultdict(list)
    for relation in relations:
        groups[relation.to_id].append(relation)
    return groups


def _create_leader_timeline(
    leader: str, relations: list[Relation], start: datetime
) -> list[SupplierSnapshot]:
    snapshots: list[SupplierSnapshot] = []
    for moment in _find_change_times(relations, start):
        visible = find_visible_relations(relations, moment)
        suppliers = tuple(sorted({line.from_id for line in visible}))
        if not snapshots or snapshots[-1].suppliers != suppliers:
            snapshots.append(SupplierSnapshot(leader, moment, suppliers))
    return snapshots


def _find_change_times(
    relations: list[Relation], start: datetime
) -> list[datetime]:
    moments = {start}
    for relation in relations:
        period = ContractPeriod(relation.known_at, relation.valid_until)
        moments.add(_round_up_to_second(relation.known_at))
        moments.add(calculate_hidden_at(period))
    return sorted(moment for moment in moments if moment >= start)


def _round_up_to_second(moment: datetime) -> datetime:
    # 파일의 시각은 초 단위다. 내리면 저장되기 전에 보이게 된다.
    if moment.microsecond == 0:
        return moment
    return moment.replace(microsecond=0) + timedelta(seconds=1)
