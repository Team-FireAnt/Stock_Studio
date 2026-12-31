"""저장해 둔 제안 가운데 승인할 수 있는 것(명세 7.7, 13절) (검증 17)."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from psycopg import Connection

from knowledge_graph.building.people_choices import RelationStatus
from knowledge_graph.errors import GraphError
from knowledge_graph.graph.graph import Graph
from knowledge_graph.measuring.study_records import (
    REAL,
    WHAT_PROPOSAL,
    find_criteria,
)
from knowledge_graph.moments import FOREVER
from knowledge_graph.storage.experiment_rows import (
    Experiment,
    read_experiments,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


class Refusal(Enum):
    """승인할 수 없는 까닭."""

    MADE_UP = "it was measured with made-up data"
    OLD_CRITERIA = "the measuring criteria changed after it. measure again"
    NOT_LAST = "a newer proposal exists"


@dataclass(frozen=True)
class Proposed:
    """제안 하나에서, 지금 쓰는 것과 다른 것."""

    number: int
    ran_at: int
    statuses: tuple[RelationStatus, ...]
    values: Mapping[str, Any]
    refusal: Refusal | None

    @property
    def names(self) -> tuple[str, ...]:
        """관계 종류의 이름과 파라미터의 이름."""
        return (*(status.name for status in self.statuses), *self.values)


def read_proposed(
    connection: Connection, graph: Graph, number: int | None = None
) -> Proposed | None:
    """`number`를 빼면 마지막 제안이다. 하나도 없으면 None이다."""
    proposals = read_experiments(connection, WHAT_PROPOSAL)
    if number is None and not proposals:
        return None
    known = {proposal.number: proposal for proposal in proposals}
    last = max(known, default=0)
    chosen = known.get(last if number is None else number)
    if chosen is None:
        raise GraphError(
            f"지식.experiments {number}: expected the number of a proposal. "
            f"the last one is {last}"
        )
    return Proposed(
        number=chosen.number,
        ran_at=chosen.ran_at,
        statuses=_find_new_statuses(graph, chosen),
        values=_find_new_values(graph, chosen),
        refusal=_find_refusal(graph, chosen, last),
    )


def choose_names(
    proposed: Proposed, names: Sequence[str]
) -> tuple[list[RelationStatus], dict[str, Any]]:
    """이름을 주지 않으면 전부다. 승인할 수 없는 제안이면 에러다."""
    if proposed.refusal is not None:
        raise GraphError(
            f"proposal {proposed.number}: expected one that can be approved "
            f"but {proposed.refusal.value}"
        )
    unknown = sorted(set(names) - set(proposed.names))
    if unknown or not proposed.names:
        raise GraphError(
            f"proposal {proposed.number}: expected names among "
            f"{list(proposed.names)} but got {unknown}"
        )
    chosen = set(names or proposed.names)
    statuses = [item for item in proposed.statuses if item.name in chosen]
    values = proposed.values
    return statuses, {name: values[name] for name in values if name in chosen}


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_new_statuses(
    graph: Graph, proposal: Experiment
) -> tuple[RelationStatus, ...]:
    """앞으로 쓰기로 이미 정해 둔 것까지 본다."""
    kinds = graph.relation_kinds
    decided = {
        name: kinds.find_row(place, FOREVER).status
        for place, name in enumerate(kinds.names)
    }
    statuses = [
        RelationStatus(**item) for item in proposal.values["statuses"]
    ]
    return tuple(
        status for status in statuses if status.status != decided[status.name]
    )


def _find_new_values(
    graph: Graph, proposal: Experiment
) -> Mapping[str, Any]:
    decided = graph.parameters.find(FOREVER)
    return {
        name: value
        for name, value in proposal.values["values"].items()
        if value != getattr(decided, name)
    }


def _find_refusal(
    graph: Graph, proposal: Experiment, last: int
) -> Refusal | None:
    criteria = find_criteria(graph.parameters.find(FOREVER))
    if proposal.values["data"] != REAL:
        return Refusal.MADE_UP
    if proposal.number != last:
        return Refusal.NOT_LAST
    if proposal.values["criteria"] != criteria:
        return Refusal.OLD_CRITERIA
    return None
