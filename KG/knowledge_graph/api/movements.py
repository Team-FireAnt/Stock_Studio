"""`/relations`의 함께 움직인 기록을 만든다 (검증 1, 4)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from knowledge_graph.api.price_book import PriceBook
from knowledge_graph.graph.coverage import PRICE
from knowledge_graph.graph.graph import Graph
from knowledge_graph.graph.relation_lookup import SupplyRow
from knowledge_graph.moments import find_day
from knowledge_graph.scores.movement_record import (
    MovementRecord,
    find_movement_record,
)


@dataclass(frozen=True)
class CoMovement:
    """`records`는 파는 회사와 사는 회사의 짝마다 하나다."""

    started_on: date
    window_days: int
    threshold: float
    records: dict[tuple[int, int], MovementRecord]


async def find_co_movement(
    graph: Graph,
    prices: PriceBook,
    center: int | None,
    rows: Sequence[SupplyRow] | None,
    at: int,
) -> CoMovement | None:
    """그달에 계산한 점수가 없거나 쓸 점수가 하나도 없으면 None."""
    month = graph.coverage.find_open_row(PRICE, at)
    if month is None or center is None or rows is None:
        return None
    parameters = graph.parameters.find(at)
    started_on = find_day(month.starts_at)
    window = await prices.read_window(
        graph,
        started_on,
        parameters.co_movement_days,
        parameters.price_refresh_seconds,
    )
    if window is None:
        return None
    records = {
        (row.seller, row.buyer): find_movement_record(
            window,
            center,
            row.buyer if row.seller == center else row.seller,
            parameters.rise_day_min_percent,
        )
        for row in rows
    }
    if records and all(item.score is None for item in records.values()):
        return None
    return CoMovement(
        started_on,
        parameters.co_movement_days,
        parameters.co_movement_min,
        records,
    )
