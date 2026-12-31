"""PostgreSQL을 따라가며 메모리의 그래프를 고친다 (검증 10).

새 번호가 생겼다는 신호를 듣고, 마지막으로 받은 번호 다음부터 읽는다. 신호를
놓쳐도 빠지지 않게 가끔 다시 본다.
"""

from dataclasses import dataclass

from knowledge_graph.errors import GraphError, ResetNeededError
from knowledge_graph.graph.graph import AddedRows, Graph
from knowledge_graph.graph.graph_compare import find_differences
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.storage.database import connect_database
from knowledge_graph.storage.graph_rows import (
    GraphRows,
    open_snapshot,
    read_generation,
    read_graph_rows,
    read_own_rows,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AppliedRows:
    """`companies`는 이어진 선이 바뀐 회사의 자리다."""

    added: AddedRows
    companies: frozenset[int]


@dataclass
class LoadedGraph:
    """답할 때 쓰는 그래프. 다시 올릴 때는 통째로 바꿔 끼운다."""

    graph: Graph
    view: LiveView
    generation: int

    def apply(self, rows: GraphRows, at: int) -> AppliedRows:
        """더한 줄이 없어도 부른다. 시간이 흘러 끝난 계약을 반영한다."""
        added = self.graph.apply(rows)
        companies = self.view.accept(added, at)
        self.view.prepare_all()
        return AppliedRows(added, frozenset(companies))

    def find_differences(self, other: "LoadedGraph") -> list[str]:
        """같은 시각의 것과 견줘 다른 것의 이름. 같으면 비어 있다."""
        views = [] if self.view.is_same(other.view) else ["near_tables"]
        return [*find_differences(self.graph, other.graph), *views]


@dataclass(frozen=True)
class CompareRows:
    """한 순간에 읽은 새 줄과, 그 순간의 DB 전체를 올린 것."""

    new_rows: GraphRows
    fresh: LoadedGraph


class GraphFollower:
    """DB와 이어진 연결 하나. 끊기면 버리고 새로 만든다."""

    def __init__(self, url: str) -> None:
        self._connection = connect_database(url)
        self._connection.execute(f"LISTEN {_CHANNEL}")

    def load(self, at: int) -> LoadedGraph:
        """전부 읽는다. 처음 켤 때와 맞춰 볼 때만 부른다."""
        generation = read_generation(self._connection)
        rows = read_graph_rows(self._connection)
        if generation == 0 or rows.last_change == 0:
            raise GraphError(
                "지식: expected a built graph but it is empty. "
                "run python -m knowledge_graph.load_sample first"
            )
        return _create_loaded(rows, at, generation)

    def wait_rows(self, loaded: LoadedGraph, timeout: float) -> GraphRows:
        """신호가 오거나 시간이 다 될 때까지 기다렸다가 새 줄을 읽는다."""
        for _ in self._connection.notifies(timeout=timeout, stop_after=1):
            break
        return self.read_rows(loaded)

    def read_rows(self, loaded: LoadedGraph) -> GraphRows:
        self._check_generation(loaded)
        return read_graph_rows(self._connection, loaded.graph.last_change)

    def read_compare_rows(self, loaded: LoadedGraph, at: int) -> CompareRows:
        """새 줄과 DB 전체를 한 순간의 모습으로 읽어야 견줄 수 있다."""
        self._check_generation(loaded)
        with open_snapshot(self._connection):
            new_rows = read_own_rows(
                self._connection, loaded.graph.last_change
            )
            all_rows = read_own_rows(self._connection, 0)
        fresh = _create_loaded(all_rows, at, loaded.generation)
        return CompareRows(new_rows, fresh)

    def close(self) -> None:
        self._connection.close()

    def _check_generation(self, loaded: LoadedGraph) -> None:
        generation = read_generation(self._connection)
        if generation != loaded.generation:
            raise ResetNeededError(
                f"지식.changes: expected generation {loaded.generation} "
                f"but got {generation}. the graph was rebuilt"
            )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_CHANNEL = "knowledge_graph_changes"


def _create_loaded(rows: GraphRows, at: int, generation: int) -> LoadedGraph:
    graph = Graph()
    graph.load(rows)
    view = LiveView(graph, at)
    view.prepare_all()
    return LoadedGraph(graph, view, generation)
