"""사건 뒤에 주인공과 연관 종목이 시장보다 얼마나 더 움직였는지 모은다.

명세 6절의 파급력이다. 10절의 답에는 자리가 없어 주소를 따로 둔다
(검증 1, 4).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta

from knowledge_graph.api.price_book import PriceBook
from knowledge_graph.graph.edges import EVENT, Node
from knowledge_graph.graph.event_lookup import (
    find_event,
    find_first_known,
    find_scores,
)
from knowledge_graph.graph.graph import Graph
from knowledge_graph.moments import find_day
from knowledge_graph.scores.impact import (
    Impact,
    ImpactPeriod,
    calculate_impact,
    find_impact_period,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ImpactAnswer:
    """`period`가 None이면 아직 그만큼 지나지 않았거나 주가를 모른다."""

    event: Node
    at: int
    period: ImpactPeriod | None = None
    impacts: Mapping[int, Impact | None] = field(default_factory=dict)


async def read_impacts(
    graph: Graph, prices: PriceBook, event: int, at: int
) -> ImpactAnswer:
    """회사는 주인공부터 연관 점수 순서다."""
    unknown = ImpactAnswer(Node(EVENT, event), at)
    if find_event(graph, event, at) is None:
        return unknown
    companies = [item.company for item in find_scores(graph, event, at)]
    known_at = find_first_known(graph, event)
    parameters = graph.parameters.find(at)
    first = find_day(known_at)
    last = first + timedelta(days=parameters.impact_days + _EXTRA_DAYS)
    moves = await prices.read_moves(
        graph, first, last, parameters.price_refresh_seconds
    )
    if moves is None:
        return unknown
    period = find_impact_period(
        moves, known_at, parameters.impact_days, at, parameters.daily_work_hour
    )
    if period is None:
        return unknown
    impacts = {
        company: calculate_impact(moves, company, period)
        for company in companies
    }
    return ImpactAnswer(Node(EVENT, event), at, period, impacts)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 쉬는 날이 이어져도 필요한 거래일이 들어올 만큼
_EXTRA_DAYS = 14
