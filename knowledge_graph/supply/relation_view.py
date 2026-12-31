"""어느 시각에 보이는 관계만 고른다. (검증 7, 8, 9)"""

from collections.abc import Iterable
from datetime import datetime

from knowledge_graph.supply.contract_period import ContractPeriod, is_visible
from knowledge_graph.supply.relation import Relation, RelationStatus


def find_visible_relations(
    relations: Iterable[Relation], at: datetime
) -> list[Relation]:
    """relations는 저장한 순서여야 한다.

    known_at이 같은 줄이 여럿이면 나중에 저장한 줄이 맞다.
    """
    latest: dict[tuple[str, str], Relation] = {}
    known = (line for line in relations if line.known_at <= at)
    for relation in sorted(known, key=lambda line: line.known_at):
        latest[relation.contract_id, relation.to_id] = relation
    return [
        relation for relation in latest.values()
        if relation.status is RelationStatus.ACTIVE
        and is_visible(
            ContractPeriod(relation.known_at, relation.valid_until), at
        )
    ]
