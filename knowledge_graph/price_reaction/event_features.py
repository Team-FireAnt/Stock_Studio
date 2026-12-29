"""경향을 계산할 때 쓸 값을 만든다. (검증 46, 48)

공시가 들어간 하루의 시작 가격보다 뒤의 정보는 쓰지 않는다. 뒤의 값을 쓰면 답을 미리 보는
것이다.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from knowledge_graph.price_reaction.contract_facts import ContractFacts
from knowledge_graph.price_reaction.excess_return import (
    DayMove,
    MissingReason,
)
from knowledge_graph.price_reaction.price_files import DailyBar

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EventFeatures:
    """알 수 없는 값은 None이다.

    past_count는 앞선 1년 동안 새 계약 공시를 낸 날의 수다. past_excess는
    시작 가격까지 5거래일의 초과 등락률을 더한 값이다. usual_value는 앞선
    20거래일 거래대금의 가운데 값이고 단위는 LS증권이 준 그대로다.
    """

    contract: ContractFacts
    past_count: int | None
    past_excess: float | None
    usual_value: float | None


def count_past_events(
    trading_days: Sequence[date],
    positions: Collection[int],
    position: int,
) -> int | None:
    """우리 데이터가 1년 치 없으면 None이다."""
    start = trading_days[position] - timedelta(days=_PAST_DAYS)
    if start < trading_days[0]:
        return None
    return sum(
        start <= trading_days[other] < trading_days[position]
        for other in positions
    )


def sum_past_excess(
    moves: Sequence[DayMove | MissingReason], position: int
) -> float | None:
    # 바로 앞자리의 움직임은 시작 가격에서 끝나서 공시 당일이 섞이지 않는다.
    if position < _PAST_MOVES:
        return None
    past = moves[position - _PAST_MOVES:position]
    if not all(isinstance(move, DayMove) for move in past):
        return None
    return sum(move.excess for move in past)


def find_usual_value(
    daily_bars: Mapping[date, DailyBar],
    trading_days: Sequence[date],
    position: int,
) -> float | None:
    if position < _VALUE_DAYS:
        return None
    days = trading_days[position - _VALUE_DAYS:position]
    values = [
        daily_bars[day].traded_value for day in days if day in daily_bars
    ]
    return median(values) if len(values) == _VALUE_DAYS else None


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

_PAST_DAYS = 365
_PAST_MOVES = 5
_VALUE_DAYS = 20
