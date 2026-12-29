"""달마다 선을 긋고, 그달에 맞았는지 센다. (검증 55, 56, 57)"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time

from knowledge_graph.co_movement.link_check import LinkResult, check_links
from knowledge_graph.co_movement.link_score import (
    Link,
    LinkParameters,
    create_links,
    find_month_starts,
)
from knowledge_graph.co_movement.stock_moves import StockMoves
from knowledge_graph.supply.contract_period import KOREA_TIME
from knowledge_graph.supply.relation import Relation
from knowledge_graph.supply.relation_view import find_visible_relations

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MonthLinks:
    """started_on은 선을 쓰기 시작한 날이다. 그 전날까지의 주가로 그었다."""

    started_on: date
    links: list[Link]
    result: LinkResult


def create_monthly_links(
    relations: Sequence[Relation],
    moves: Mapping[str, StockMoves],
    trading_days: Sequence[date],
    first_day: date,
    parameters: LinkParameters,
) -> list[MonthLinks]:
    """first_day가 든 달부터 마지막 거래일이 든 달까지."""
    starts = find_month_starts(trading_days)
    ends = [*starts[1:], len(trading_days)]
    return [
        _create_month(
            find_pairs(relations, moves, trading_days[start]),
            moves, trading_days[start], range(start, end), parameters,
        )
        for start, end in zip(starts, ends)
        if trading_days[start] >= first_day.replace(day=1)
    ]


def find_pairs(
    relations: Sequence[Relation],
    moves: Mapping[str, StockMoves],
    day: date,
) -> set[tuple[str, str]]:
    """그날 0시에 알려져 있던 공급 관계. 가격이 아예 없는 회사는 뺀다."""
    at = datetime.combine(day, time(), KOREA_TIME)
    return {
        (line.from_id, line.to_id)
        for line in find_visible_relations(relations, at)
        if line.from_id != line.to_id
        and line.from_id in moves and line.to_id in moves
    }


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_month(
    pairs: set[tuple[str, str]],
    moves: Mapping[str, StockMoves],
    started_on: date,
    days: range,
    parameters: LinkParameters,
) -> MonthLinks:
    links = create_links(pairs, moves, days.start, parameters.window)
    result = check_links(links, moves, days, parameters.threshold)
    return MonthLinks(started_on, links, result)
