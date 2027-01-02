"""이겨야 할 상대와 겨루기(명세 8.3) (검증 1, 11).

사건마다 주인공을 빼고 몇 곳씩 고르고, 그날 크게 움직인 종목을 몇 개 맞혔는지
센다. 모두 사건을 안 그 순간까지 알려진 것만 쓴다.
"""

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from knowledge_graph.graph.event_lookup import (
    find_event_themes,
    find_mentioned,
    find_subjects,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.live_view import LiveView
from knowledge_graph.measuring.periods import Period
from knowledge_graph.measuring.relation_gap import Records
from knowledge_graph.measuring.stock_days import StockRow
from knowledge_graph.moments import find_day
from knowledge_graph.prices.market_moves import (
    MarketMoves,
    find_traded_values,
)
from knowledge_graph.scores.relatedness import EventStart, calculate_related

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

RANDOM = "아무거나 고르기"
EQUAL = "모든 관계에 똑같은 값"
OUTSIDE = "GPT에게 묻기"
OURS = "우리 점수"

# 고른 회사의 자리. 앞에 있는 것일수록 먼저 고른 것이다. 없는 회사는 -1이다.
type Picks = Sequence[int]


@dataclass(frozen=True)
class ContestEvent:
    """`day`는 그 사건이 종가에 가장 먼저 들어가는 회사의 날이다.

    `chance`는 주인공을 뺀 아무 종목이나 골랐을 때 맞을 비율이다. 전날 거래된
    종목 가운데서 고른다.
    """

    number: int
    known_at: int
    day: int
    start: EventStart
    chance: float


def list_contest_events(
    records: Records, moves: MarketMoves, period: Period, at: int
) -> list[ContestEvent]:
    """그 구간에 처음 안 사건 전부. 먼저 안 것부터다.

    `at`까지 떼어 냈거나 다른 사건과 합친 것은 뺀다. 같은 일을 두 번 세지
    않는다. 저녁 거래가 어느 회사의 종가에 들었는지 모르는 날도 뺀다.
    """
    graph, days = records.graph, records.stock_days.days
    closes = records.news_days.closes
    numbers, moments = _find_first_moments(graph, at)
    sessions = closes.find_first_sessions(moments)
    last_sessions = closes.find_last_sessions(moments)
    is_past = (moments >= closes.latest[0]) & (last_sessions < len(days))
    order = np.lexsort((numbers, moments))
    chosen = [
        (int(numbers[i]), int(moments[i]), int(sessions[i]))
        for i in order[is_past[order]].tolist()
        if period.first_day <= days[sessions[i]]
        and days[last_sessions[i]] <= period.last_day
        and closes.is_clear(sessions[i], last_sessions[i])
    ]
    starts = [
        _find_start(graph, number, known_at) for number, known_at, _ in chosen
    ]
    return [
        ContestEvent(
            number=number,
            known_at=known_at,
            day=day,
            start=start,
            chance=_find_chance(
                _pick_row(records, known_at), moves, known_at, start
            ),
        )
        for (number, known_at, day), start in zip(chosen, starts, strict=True)
        if start.subjects or start.themes
    ]


def pick_by_score(
    graph: Graph,
    moves: MarketMoves,
    events: Sequence[ContestEvent],
    pick_count: int,
) -> Iterator[tuple[int, ...]]:
    """사건마다 연관 점수가 높은 곳. `events`는 앞선 것부터여야 한다.

    이어진 상장사가 모자라면 그만큼 적게 고른다.
    """
    if not events:
        return
    view = LiveView(graph, events[0].known_at)
    traded_day, traded_values = None, {}
    for event in events:
        view.advance(event.known_at)
        if find_day(event.known_at) != traded_day:
            traded_day = find_day(event.known_at)
            traded_values = find_traded_values(moves, traded_day)
        related = calculate_related(graph, view, event.start, traded_values)
        listed = [
            item.company
            for item in related
            if item.rank_without_subject is not None
            and graph.companies[item.company].market is not None
        ]
        yield tuple(listed[:pick_count])


def count_hits(
    records: Records,
    events: Sequence[ContestEvent],
    picks: Sequence[Picks],
    pick_count: int,
) -> float:
    """맞힌 수의 합. 모자라게 고른 자리는 아무거나 골랐을 때의 몫으로 센다.

    그래야 적게 고른 쪽도 많이 고른 쪽도 유리하지 않다. 아무것도 고르지 않은
    것은 모두 아무거나 고른 것과 같다. 그날의 움직임을 모르면 틀린 것이다.
    """
    big_moves, closes = records.stock_days.big_moves, records.news_days.closes
    total = 0.0
    for event, chosen in zip(events, picks, strict=True):
        filled = chosen[:pick_count]
        known = np.array([item for item in filled if item >= 0], np.int64)
        sessions = closes.find_sessions(event.known_at, known)
        hits = int((big_moves[sessions, known] == 1).sum())
        total += hits + (pick_count - len(filled)) * event.chance
    return round(total, _DIGITS)


@dataclass(frozen=True)
class ContestResult:
    """`hits`는 상대마다 맞힌 수다. 겨루지 않은 상대는 들어 있지 않다."""

    event_count: int
    pick_count: int
    hits: Mapping[str, float]

    def is_ours_ahead(self) -> bool:
        """똑같은 값과 비기면 이긴 것이 아니다."""
        return self.hits[OURS] > self.hits[EQUAL]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 더하는 순서 때문에 생기는 끝자리 차이는 비긴 것으로 본다
_DIGITS = 6


def _find_first_moments(
    graph: Graph, at: int
) -> tuple[np.ndarray, np.ndarray]:
    """지금도 남아 있는 사건의 번호와, 그것을 처음 안 시각."""
    events = graph.events
    numbers, places = np.unique(events["event"], return_inverse=True)
    moments = np.full(len(numbers), np.iinfo(np.int64).max)
    np.minimum.at(moments, places, events["known_at"])
    alive = events.keep_valid(np.arange(len(events)), at)
    is_alive = np.isin(numbers, events["event"][alive])
    return numbers[is_alive], moments[is_alive]


def _find_start(graph: Graph, event: int, at: int) -> EventStart:
    return EventStart(
        subjects=tuple(find_subjects(graph, event, at)),
        mentioned=tuple(find_mentioned(graph, event, at)),
        themes=tuple(find_event_themes(graph, event, at)),
    )


def _pick_row(records: Records, known_at: int) -> StockRow:
    """회사마다 그 사건이 종가에 처음 들어가는 날의 값."""
    everyone = np.arange(len(records.graph.companies))
    days = records.news_days.closes.find_sessions(known_at, everyone)
    return records.stock_days.pick_row(days)


def _find_chance(
    stock_row: StockRow, moves: MarketMoves, known_at: int, start: EventStart
) -> float:
    """고를 수 있는 곳이 하나도 없으면 0이다."""
    row = moves.find_first_day(find_day(known_at)) - 1
    if row < 0:
        return 0.0
    can_pick = ~np.isnan(moves.traded_values[row])
    can_pick[list(start.subjects)] = False
    count = int(can_pick.sum())
    hits = int((stock_row.big_moves[can_pick] == 1).sum())
    return hits / count if count else 0.0
