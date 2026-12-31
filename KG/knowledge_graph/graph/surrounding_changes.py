"""한 기간에 가운데 것의 둘레가 어떻게 바뀌었는지(명세 10.3) (검증 1, 2, 16, 20).

바뀔 수 있는 시각마다 둘레에서 바뀔 수 있는 종류를 새로 찾아 앞의 것과
견준다. 그래서 첫 모습에 바뀐 것을 끝까지 적용하면 그 시각에 물은 모습과 늘
같다.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from knowledge_graph.graph.change_moments import (
    ChangeMoment,
    find_change_moments,
)
from knowledge_graph.graph.edges import (
    EVENT,
    ISSUE,
    Edge,
    Node,
    Surroundings,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.surroundings import (
    choose_edges,
    find_current_node,
    find_nodes,
    find_surroundings,
    find_version_rows,
    is_node_known,
    renew_surroundings,
)
from knowledge_graph.kinds import STAGES

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

ADD = "add"
UPDATE = "update"
REMOVE = "remove"


@dataclass(frozen=True)
class NodeVersion:
    """`row`는 사건이나 이슈의 이름이 적힌 줄(seq), `stage`는 사건의 단계다."""

    node: Node
    row: int | None = None
    stage: str | None = None


@dataclass(frozen=True)
class Change:
    """`node`와 `edge` 가운데 하나만 있다. `no`는 그때의 마지막 번호다."""

    no: int
    at: int
    action: str
    node: NodeVersion | None = None
    edge: Edge | None = None


@dataclass(frozen=True)
class Snapshot:
    """한 시각의 둘레. `nodes`에는 가운데도 들어 있다.

    가운데 사건을 다른 사건과 합친 뒤면 `center`는 남은 사건이다.
    """

    center: Node
    nodes: Mapping[Node, NodeVersion]
    edges: Mapping[tuple[Node, Node, str], Edge]


@dataclass(frozen=True)
class ChangeLog:
    start: Snapshot
    changes: tuple[Change, ...]

    def find_text_rows(self) -> list[int]:
        """이름을 읽어야 하는 줄(seq)."""
        versions = [
            *self.start.nodes.values(),
            *(change.node for change in self.changes),
        ]
        rows = {item.row for item in versions if item is not None}
        return sorted(row for row in rows if row is not None)


def find_change_log(
    graph: Graph, center: Node, first: int, last: int
) -> ChangeLog:
    """`first` 때의 모습과, 그 뒤 `last`까지 바뀐 것."""
    limit = graph.parameters.find(last).near_table_size
    surroundings = _find_known_surroundings(graph, center, first)
    start = _create_snapshot(graph, surroundings, first, limit)
    before, changes = start, []
    for moment in find_change_moments(graph, center, first, last):
        surroundings = _move_surroundings(graph, center, surroundings, moment)
        after = _create_snapshot(graph, surroundings, moment.at, limit)
        changes += [
            Change(moment.no, moment.at, **item)
            for item in _compare(before, after)
        ]
        before = after
    return ChangeLog(start, tuple(changes))


def find_snapshot(
    graph: Graph, center: Node, at: int, limit: int
) -> Snapshot:
    """아직 없던 것이면 비어 있다."""
    surroundings = _find_known_surroundings(graph, center, at)
    return _create_snapshot(graph, surroundings, at, limit)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_known_surroundings(
    graph: Graph, center: Node, at: int
) -> Surroundings:
    """합친 사건이면 남은 사건의 둘레. 아직 없던 것이면 선이 없다."""
    center = find_current_node(graph, center, at)
    if not is_node_known(graph, center, at):
        return Surroundings(center, {}, frozenset())
    return find_surroundings(graph, center, at)


def _move_surroundings(
    graph: Graph, center: Node, before: Surroundings, moment: ChangeMoment
) -> Surroundings:
    """사건과 이슈는 새로 생기거나 합칠 수 있어서 처음부터 다시 찾는다."""
    if center.type in (EVENT, ISSUE):
        return _find_known_surroundings(graph, center, moment.at)
    return renew_surroundings(graph, before, moment.at, moment.kinds)


def _create_snapshot(
    graph: Graph, surroundings: Surroundings, at: int, limit: int
) -> Snapshot:
    center = surroundings.center
    if not surroundings.edges:
        return Snapshot(center, {}, {})
    edges = choose_edges(surroundings, limit)
    nodes = [center, *find_nodes(center, edges)]
    rows = find_version_rows(graph, nodes, at)
    return Snapshot(
        center=center,
        nodes={
            node: _create_version(graph, node, rows.get(node))
            for node in nodes
        },
        edges={(edge.start, edge.end, edge.kind): edge for edge in edges},
    )


def _create_version(
    graph: Graph, node: Node, row: int | None
) -> NodeVersion:
    if row is None:
        return NodeVersion(node)
    if node.type != EVENT:
        return NodeVersion(node, int(graph.issues["seq"][row]))
    events = graph.events
    stage = STAGES[events["stage"][row]]
    return NodeVersion(node, int(events["seq"][row]), stage)


def _compare(before: Snapshot, after: Snapshot) -> Iterator[dict[str, Any]]:
    """차례로 적용해도 끝이 없는 선이 생기지 않는 순서다."""
    for key, edge in before.edges.items():
        if key not in after.edges:
            yield {"action": REMOVE, "edge": edge}
    for node, version in before.nodes.items():
        if node not in after.nodes:
            yield {"action": REMOVE, "node": version}
    for node, version in after.nodes.items():
        if node not in before.nodes:
            yield {"action": ADD, "node": version}
        elif version != before.nodes[node]:
            yield {"action": UPDATE, "node": version}
    for key, edge in after.edges.items():
        if key not in before.edges:
            yield {"action": ADD, "edge": edge}
        elif edge.strength != before.edges[key].strength:
            yield {"action": UPDATE, "edge": edge}
