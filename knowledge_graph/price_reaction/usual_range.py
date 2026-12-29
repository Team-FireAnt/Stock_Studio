"""그 종목이 평소에 얼마나 움직이는지 구한다. (검증 18, 19)"""

from bisect import bisect_left, insort
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import Enum

from knowledge_graph.price_reaction.excess_return import (
    DayMove,
    MissingReason,
)

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

# 평소로 볼 앞선 거래일의 수. 약 1년이다.
USUAL_DAYS = 240
# 쓸 수 있는 날이 이보다 적으면 평소를 모른다고 본다.
MINIMUM_DAYS = 120
# 위와 아래에서 각각 이만큼을 크게 움직인 날로 본다.
BIG_MOVE_SHARE = 0.05


class MoveSize(Enum):
    BIG_UP = "크게 오름"
    BIG_DOWN = "크게 내림"
    USUAL = "보통"
    UNKNOWN = "모름"


@dataclass(frozen=True)
class UsualRange:
    """low 이하면 크게 내린 것, high 이상이면 크게 오른 것이다."""

    low: float
    high: float
    day_count: int


def get_quiet_excesses(
    moves: Sequence[DayMove | MissingReason],
    blocked_positions: Collection[int],
) -> list[float | None]:
    """공시가 있거나 가격이 없던 자리는 None이다."""
    return [
        move.excess
        if i not in blocked_positions and isinstance(move, DayMove) else None
        for i, move in enumerate(moves)
    ]


def create_usual_ranges(
    quiet_excesses: Sequence[float | None],
) -> list[UsualRange | None]:
    """자리마다 그보다 앞선 날만 본 평소. 날이 모자라면 None이다.

    날마다 새로 정렬하면 느려서, 정렬된 목록에 하루를 끼워 넣고 가장 오래된
    하루를 뺀다.
    """
    ranges: list[UsualRange | None] = []
    past: list[float] = []
    for position, excess in enumerate(quiet_excesses):
        ranges.append(_create_range(past))
        if excess is not None:
            insort(past, excess)
        oldest = position - USUAL_DAYS
        if oldest >= 0 and quiet_excesses[oldest] is not None:
            del past[bisect_left(past, quiet_excesses[oldest])]
    return ranges


def compare_with_usual(excess: float, usual: UsualRange | None) -> MoveSize:
    if usual is None:
        return MoveSize.UNKNOWN
    if excess >= usual.high:
        return MoveSize.BIG_UP
    if excess <= usual.low:
        return MoveSize.BIG_DOWN
    return MoveSize.USUAL


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _create_range(past: Sequence[float]) -> UsualRange | None:
    if len(past) < MINIMUM_DAYS:
        return None
    count = int(len(past) * BIG_MOVE_SHARE)
    return UsualRange(past[count - 1], past[-count], len(past))
