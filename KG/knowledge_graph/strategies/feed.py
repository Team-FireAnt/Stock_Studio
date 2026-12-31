"""전략 실행기의 복사본을 채우고 고칠 것을 만든다 (검증 1, 8, 15).

실행기는 처음에 모습 하나를 받고, 그 뒤로는 바뀐 것만 받는다. 마지막으로
받은 번호를 말하면 그다음부터 준다. 실시간과 백테스트가 같은 함수를 쓴다.
"""

from collections.abc import Iterable, Iterator, Mapping

import numpy as np

from knowledge_graph.graph.graph import Graph
from knowledge_graph.moments import DAY, FOREVER
from knowledge_graph.strategies.changes import (
    Change,
    EventRemoval,
    FeedPart,
    RelationChange,
)
from knowledge_graph.strategies.coverage_changes import (
    create_coverage_changes,
    create_coverage_state,
)
from knowledge_graph.strategies.event_changes import (
    create_event_changes,
    find_event_moments,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


def create_state(graph: Graph, at: int, is_backtest: bool = False) -> FeedPart:
    """`at` 때의 모습. 빈 복사본에 차례로 넣는다.

    사건은 최근 `recent_event_days`일 안에 바뀐 것만 넣는다.
    """
    first = at - graph.parameters.find(at).recent_event_days * DAY
    moments = find_event_moments(graph, _find_known_rows(graph, first, at))
    latest = {moment.event: moment for moment in moments}
    changes = [
        *create_coverage_state(graph, at),
        *_create_relation_changes(graph, _find_current_relations(graph, at)),
        *create_event_changes(graph, list(latest.values()), is_backtest),
    ]
    kept = [change for change in changes if not _is_removal(change)]
    return FeedPart(_find_last_known(graph, at), _sort_changes(kept))


def find_new_changes(graph: Graph, after: int) -> FeedPart:
    """실시간. `after`번 다음에 바뀐 것을 번호가 끊기지 않게 준다."""
    rows = {
        name: np.flatnonzero(table["seq"] > after)
        for name, table in graph.tables.items()
    }
    changes = [
        *create_coverage_changes(graph, lambda row: row.seq > after),
        *_create_relation_changes(graph, rows["relations"]),
        *create_event_changes(
            graph, find_event_moments(graph, rows), is_backtest=False
        ),
    ]
    return FeedPart(graph.last_change, _sort_changes(changes))


def find_period_changes(graph: Graph, first: int, last: int) -> FeedPart:
    """백테스트. `first` 다음부터 `last`까지 안 것을 안 순서로 준다."""
    rows = _find_known_rows(graph, first, last)
    changes = [
        *create_coverage_changes(
            graph, lambda row: first < row.known_at <= last
        ),
        *_create_relation_changes(graph, rows["relations"]),
        *create_event_changes(
            graph, find_event_moments(graph, rows), is_backtest=True
        ),
    ]
    return FeedPart(_find_last_known(graph, last), _sort_changes(changes))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _find_known_rows(
    graph: Graph, first: int, last: int
) -> Mapping[str, np.ndarray]:
    """`first` 다음부터 `last`까지 안 줄."""
    return {
        name: np.flatnonzero(
            (first < table["known_at"]) & (table["known_at"] <= last)
        )
        for name, table in graph.tables.items()
    }


def _find_current_relations(graph: Graph, at: int) -> np.ndarray:
    """`at`에 살아 있거나, 알고는 있지만 아직 시작하지 않은 선."""
    relations = graph.relations
    is_known = relations["known_at"] <= at
    return np.flatnonzero(is_known & (at < relations["valid_until"]))


def _create_relation_changes(
    graph: Graph, rows: np.ndarray
) -> Iterator[RelationChange]:
    relations, names = graph.relations, graph.relation_kinds.names
    for row in rows.tolist():
        ends_at = int(relations["ends_at"][row])
        yield RelationChange(
            no=int(relations["seq"][row]),
            at=int(relations["known_at"][row]),
            relation=int(relations["relation"][row]),
            kind=names[relations["kind"][row]],
            from_company=int(relations["from_company"][row]),
            to_company=_find_place(relations["to_company"][row]),
            to_theme=_find_place(relations["to_theme"][row]),
            starts_at=int(relations["valid_from"][row]),
            ends_at=None if ends_at == FOREVER else ends_at,
            is_active=bool(relations["is_active"][row]),
            strength=_find_strength(relations["strength"][row]),
            strength_back=_find_strength(relations["strength_back"][row]),
        )


def _find_place(value: np.integer) -> int | None:
    return int(value) if value >= 0 else None


def _find_strength(value: np.floating) -> float | None:
    return None if np.isnan(value) else float(value)


def _is_removal(change: Change) -> bool:
    """처음 모습에는 끊긴 선도, 지울 사건도 없다."""
    return isinstance(change, EventRemoval) or (
        isinstance(change, RelationChange) and not change.is_active
    )


def _find_last_known(graph: Graph, at: int) -> int:
    """`at`까지 안 줄 가운데 가장 큰 번호."""
    numbers = [
        table["seq"][table["known_at"] <= at].max(initial=0)
        for table in graph.tables.values()
    ]
    rows = graph.coverage.history
    known = [row.seq for row in rows if row.known_at <= at]
    return max(0, *map(int, numbers), *known)


def _sort_changes(changes: Iterable[Change]) -> tuple[Change, ...]:
    return tuple(sorted(changes, key=lambda change: (change.at, change.no)))
