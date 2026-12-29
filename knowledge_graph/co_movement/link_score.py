"""두 회사가 얼마나 비슷하게 움직였는지 점수를 매긴다. (검증 54, 55)"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from math import sqrt
from operator import mul
from statistics import fmean

from knowledge_graph.co_movement.stock_moves import StockMoves

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LinkParameters:
    """window는 돌아볼 거래일 수, threshold는 선으로 볼 가장 낮은 점수다."""

    window: int
    threshold: float


@dataclass(frozen=True)
class Link:
    """score는 -1~1이다. None은 안 비슷한 것이 아니라 모르는 것이다."""

    seller: str
    buyer: str
    score: float | None


def find_month_starts(trading_days: Sequence[date]) -> list[int]:
    """달마다 첫 거래일의 자리. 목록의 첫날은 달의 중간일 수 있어 뺀다."""
    return [
        i for i in range(1, len(trading_days))
        if trading_days[i].month != trading_days[i - 1].month
    ]


def create_links(
    pairs: Iterable[tuple[str, str]],
    moves: Mapping[str, StockMoves],
    start: int,
    window: int,
) -> list[Link]:
    """start 바로 앞 거래일까지만 본다. pairs는 (파는 회사, 사는 회사)다."""
    pairs = sorted(set(pairs))
    shapes = {
        code: _create_shape(moves, code, start, window)
        for code in {code for pair in pairs for code in pair}
    }
    return [
        Link(seller, buyer, _calculate_score(shapes[seller], shapes[buyer]))
        for seller, buyer in pairs
    ]


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 소수 계산의 오차로 0이 아주 작은 수가 될 수 있다.
_SMALLEST_LENGTH = 1e-9


def _create_shape(
    moves: Mapping[str, StockMoves], code: str, start: int, window: int
) -> list[float] | None:
    """평균 0, 길이 1로 맞춘 등락률. 둘을 곱해 더하면 상관계수가 된다."""
    if code not in moves or start < window:
        return None
    values = moves[code].excesses[start - window:start]
    if None in values:
        return None
    average = fmean(values)
    centered = [value - average for value in values]
    length = sqrt(sum(map(mul, centered, centered)))
    # 한 번도 움직이지 않은 종목은 비슷한지 알 수 없다.
    if length < _SMALLEST_LENGTH:
        return None
    return [value / length for value in centered]


def _calculate_score(
    seller: list[float] | None, buyer: list[float] | None
) -> float | None:
    if seller is None or buyer is None:
        return None
    return sum(map(mul, seller, buyer))
