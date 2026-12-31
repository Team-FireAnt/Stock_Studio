"""파급력. 사건 뒤에 주가가 시장보다 얼마나 더 움직였는지(명세 6절).

있었던 일만 적는다. 사건 때문이라는 뜻도, 앞으로 그럴 것이라는 뜻도
아니다 (검증 1, 4).
"""

from dataclasses import dataclass
from datetime import date

import numpy as np

from knowledge_graph.moments import HOUR, find_day_start
from knowledge_graph.prices.market_moves import MarketMoves
from knowledge_graph.trading_calendar import find_regular_close

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Impact:
    """모두 %다. `market_change`는 같은 시장 종목들의 평균이다."""

    company: int
    change: float
    market_change: float

    @property
    def excess(self) -> float:
        return self.change - self.market_change


@dataclass(frozen=True)
class ImpactPeriod:
    """양끝을 넣은 거래일."""

    first_day: date
    last_day: date


def find_impact_period(
    moves: MarketMoves, moment: int, day_count: int, at: int, usable_hour: int
) -> ImpactPeriod | None:
    """사건을 안 뒤에 처음 끝나는 정규장부터 `day_count`거래일.

    `at`까지 하루 봉이 다 나오지 않았으면 None이다. 장중에 나온 사건이면 그날
    사건보다 먼저 움직인 것도 들어 있고, 15:30 뒤에 나온 사건이면 그날 저녁에
    움직인 것은 빠진다. 하루 봉으로는 가를 수 없다.
    """
    later = [day for day in moves.days if moment < find_regular_close(day)]
    days = later[:day_count]
    if len(days) < day_count:
        return None
    if not is_day_usable(days[-1], at, usable_hour):
        return None
    return ImpactPeriod(days[0], days[-1])


def is_day_usable(day: date, at: int, usable_hour: int) -> bool:
    """그 시각에 그날의 하루 봉을 이미 알고 있는지."""
    return find_day_start(day) + usable_hour * HOUR <= at


def calculate_impact(
    moves: MarketMoves, company: int, period: ImpactPeriod
) -> Impact | None:
    """그 기간에 값을 모르는 날이 하루라도 있으면 None."""
    first = moves.find_first_day(period.first_day)
    last = moves.find_first_day(period.last_day) + 1
    changes = moves.changes[first:last, company]
    market_changes = changes - moves.excess[first:last, company]
    change = _compound(changes)
    market_change = _compound(market_changes)
    if np.isnan(change) or np.isnan(market_change):
        return None
    return Impact(company, change, market_change)


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _compound(changes: np.ndarray) -> float:
    """하루 등락률(%)을 이어 붙인 기간의 등락률."""
    return float((np.prod(1 + changes / 100) - 1) * 100)
