"""무엇이 바뀌었는지만 화면에 알린다(명세 10.4).

받는 쪽이 느리면 신호를 쌓지 않고 합친다. 몇 번 바뀌었든 한 번만 다시
물으면 되기 때문이다.
"""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.company_edges import find_relation_edges
from knowledge_graph.graph.edges import (
    COMPANY,
    EVENT,
    ISSUE,
    THEME_NODE,
    Node,
)
from knowledge_graph.graph.event_lookup import find_scores
from knowledge_graph.graph.follower import AppliedRows
from knowledge_graph.graph.graph import AddedRows, Graph

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Signal:
    """`nodes`가 None이면 모두 다시 물어야 한다."""

    nodes: frozenset[Node] | None
    no: int


class Listener:
    """듣는 쪽 하나. 가져가기 전에 온 신호는 하나로 합친다."""

    def __init__(self) -> None:
        self._waiting: Signal | None = None
        self._is_ready = asyncio.Event()

    def add(self, signal: Signal) -> None:
        self._waiting = _merge(self._waiting, signal)
        self._is_ready.set()

    async def wait(self) -> Signal:
        while self._waiting is None:
            self._is_ready.clear()
            await self._is_ready.wait()
        signal, self._waiting = self._waiting, None
        return signal


class SignalBoard:
    def __init__(self) -> None:
        self._listeners: set[Listener] = set()

    @contextmanager
    def listen(self) -> Iterator[Listener]:
        listener = Listener()
        self._listeners.add(listener)
        try:
            yield listener
        finally:
            self._listeners.discard(listener)

    def send(self, signal: Signal) -> None:
        for listener in self._listeners:
            listener.add(signal)


def create_signal(
    graph: Graph, applied: AppliedRows, at: int
) -> Signal | None:
    """화면에 보이는 것이 달라지지 않으면 None."""
    added, last_change = applied.added, graph.last_change
    if added.has_new_rules or added.has_new_coverage:
        # "없음"이 "모름"으로 바뀌는 것은 어느 화면에나 걸린다
        return Signal(None, last_change)
    nodes = {
        *(Node(COMPANY, company) for company in applied.companies),
        *_find_written_nodes(graph, added),
        *_find_related_nodes(graph, added, at),
        *_find_gap_nodes(graph, added.gap_companies, at),
    }
    return Signal(frozenset(nodes), last_change) if nodes else None


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _merge(before: Signal | None, after: Signal) -> Signal:
    if before is None:
        return after
    if before.nodes is None or after.nodes is None:
        return Signal(None, after.no)
    return Signal(before.nodes | after.nodes, after.no)


_NODE_COLUMNS = {
    "relations": {
        "from_company": COMPANY,
        "to_company": COMPANY,
        "to_theme": THEME_NODE,
    },
    "events": {"event": EVENT},
    "event_sources": {"event": EVENT},
    "event_links": {"event": EVENT, "company": COMPANY, "theme": THEME_NODE},
    "event_scores": {"event": EVENT},
    "issues": {"issue": ISSUE, "event": EVENT},
}


def _find_written_nodes(graph: Graph, added: AddedRows) -> Iterator[Node]:
    """방금 더한 줄에 적힌 것."""
    for table, columns in _NODE_COLUMNS.items():
        rows = list(added.find(table))
        for column, kind in columns.items():
            numbers = np.unique(graph.tables[table][column][rows]).tolist()
            yield from (Node(kind, item) for item in numbers if item >= 0)


def _find_related_nodes(
    graph: Graph, added: AddedRows, at: int
) -> Iterator[Node]:
    """기사가 붙거나 점수가 바뀌면 연관된 회사의 화면도 달라진다."""
    events = {
        event
        for name in ("event_sources", "event_scores")
        for event in graph.tables[name]["event"][
            list(added.find(name))
        ].tolist()
    }
    for event in events:
        for item in find_scores(graph, event, at):
            yield Node(COMPANY, item.company)


def _find_gap_nodes(
    graph: Graph, companies: frozenset[int], at: int
) -> Iterator[Node]:
    """거래가 풀린 회사는 아직 화면에 없어서, 이어진 것까지 알린다."""
    for company in companies:
        center = Node(COMPANY, company)
        yield center
        for edges in find_relation_edges(graph, center, at).values():
            yield from (edge.find_other(center) for edge in edges)
