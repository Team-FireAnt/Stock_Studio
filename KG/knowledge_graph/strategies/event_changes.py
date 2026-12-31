"""전략에 줄 사건을 고른다 (검증 8, 27).

본문이나 공시까지 확인한 것만 준다. 앞에 준 것을 쓸 수 없게 되면 지우라고
알린다. 준 적이 없는 것은 떼어도 알리지 않는다.
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.event_lookup import (
    EventState,
    find_event,
    find_event_themes,
    find_first_known,
    find_mentioned,
    find_scores,
    find_subjects,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.moments import convert_seconds
from knowledge_graph.scores.attention import find_event_ratio
from knowledge_graph.strategies.changes import EventChange, EventRemoval

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

EVENT_TABLES = ("events", "event_sources", "event_links", "event_scores")


@dataclass(frozen=True)
class EventMoment:
    """사건 하나가 한꺼번에 바뀐 때. 사건과 점수를 나눠 보내지 않는다."""

    no: int
    at: int
    event: int


def find_event_moments(
    graph: Graph, rows: Mapping[str, np.ndarray]
) -> list[EventMoment]:
    """표마다 고른 줄을 사건과 안 시각으로 묶는다. 안 순서다."""
    numbers: dict[tuple[int, int], int] = {}
    for name in EVENT_TABLES:
        for no, at, event in _list_marks(graph, name, rows[name]):
            numbers[at, event] = max(numbers.get((at, event), 0), no)
    moments = [
        EventMoment(no, at, event) for (at, event), no in numbers.items()
    ]
    return sorted(moments, key=lambda moment: (moment.at, moment.no))


def create_event_changes(
    graph: Graph, moments: Sequence[EventMoment], is_backtest: bool
) -> Iterator[EventChange | EventRemoval]:
    for moment in moments:
        event, at = moment.event, moment.at
        state = find_usable_event(graph, event, at, is_backtest)
        if state is not None:
            yield _create_change(graph, moment, state)
        elif find_usable_event(graph, event, at - 1, is_backtest) is not None:
            yield EventRemoval(moment.no, at, event)


def find_usable_event(
    graph: Graph, event: int, at: int, is_backtest: bool
) -> EventState | None:
    """전략이 써도 되는 사건만(명세 9.3의 표).

    요약으로만 확인한 것은 옛 기사를 백테스트에 쓸 때만 된다. 실시간으로
    받은 것은 나중에 백테스트해도 쓰지 않는다.
    """
    state = find_event(graph, event, at)
    if state is None or not state.is_checked or state.is_unsure:
        return None
    if state.checked_by == "summary" and (state.is_live or not is_backtest):
        return None
    name = graph.event_kinds.find_confirmed_name(state.kind, state.known_at)
    return None if name is None else state


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _list_marks(
    graph: Graph, name: str, rows: np.ndarray
) -> Iterator[tuple[int, int, int]]:
    table = graph.tables[name]
    columns = [table[column][rows] for column in ("seq", "known_at", "event")]
    return zip(*(column.tolist() for column in columns), strict=True)


def _create_change(
    graph: Graph, moment: EventMoment, state: EventState
) -> EventChange:
    event, at = moment.event, moment.at
    return EventChange(
        no=moment.no,
        at=at,
        event=event,
        kind=graph.event_kinds.find_confirmed_name(state.kind, state.known_at),
        stage=state.stage,
        checked_by=state.checked_by,
        is_late=state.is_live and _is_late(graph, event, at),
        subjects=tuple(find_subjects(graph, event, at)),
        mentioned=tuple(find_mentioned(graph, event, at)),
        themes=tuple(find_event_themes(graph, event, at)),
        scores=tuple(find_scores(graph, event, at)),
        usual_ratio=find_event_ratio(graph, event, at),
    )


def _is_late(graph: Graph, event: int, at: int) -> bool:
    """처음 알고 나서 `body_timeout_seconds` 안에 확인하지 못했는가."""
    events = graph.events
    rows = events.find_all_rows("event", event)
    checked_at = events["known_at"][rows[events["is_checked"][rows]]].min()
    seconds = graph.parameters.find(at).body_timeout_seconds
    limit = find_first_known(graph, event) + convert_seconds(seconds)
    return bool(checked_at > limit)
