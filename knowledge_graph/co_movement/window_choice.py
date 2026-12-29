"""앞선 해의 자료만으로 돌아볼 기간을 고른다. (검증 35)

고르는 규칙은 decisions/parameter.md의 1부에 있다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from statistics import fmean

from knowledge_graph.co_movement.link_check import HitCount, count_hits
from knowledge_graph.co_movement.link_score import (
    create_links,
    find_month_starts,
)
from knowledge_graph.co_movement.monthly_links import find_pairs
from knowledge_graph.co_movement.stock_moves import StockMoves
from knowledge_graph.price_reaction.errors import PriceError
from knowledge_graph.supply.relation import Relation

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------

CANDIDATES = (60, 120, 180, 250)


@dataclass(frozen=True)
class PairMonth:
    """한 짝의 한 달. scores는 후보 기간마다의 점수다."""

    year: int
    scores: tuple[float, ...]
    count: HitCount


def create_pair_months(
    relations: Sequence[Relation],
    moves: Mapping[str, StockMoves],
    trading_days: Sequence[date],
    first_year: int,
    candidates: Sequence[int] = CANDIDATES,
) -> list[PairMonth]:
    """모든 후보의 점수를 아는 짝만 준다. 그래야 같은 짝으로 비교한다."""
    starts = find_month_starts(trading_days)
    return [
        pair_month
        for start, end in zip(starts, [*starts[1:], len(trading_days)])
        if trading_days[start].year >= first_year
        for pair_month in _create_month(
            find_pairs(relations, moves, trading_days[start]),
            moves, trading_days[start].year, range(start, end), candidates,
        )
    ]


def choose_window(
    pair_months: Sequence[PairMonth],
    year: int,
    candidates: Sequence[int] = CANDIDATES,
) -> tuple[int, list[float]]:
    """year에 쓸 기간과, 후보마다 선이 있을 때와 없을 때의 차이.

    year보다 앞선 해만 본다. 앞선 해가 없으면 PriceError.
    """
    groups: dict[int, list[PairMonth]] = {}
    for item in pair_months:
        if item.year < year:
            groups.setdefault(item.year, []).append(item)
    if not groups:
        raise PriceError(f"expected months before {year} but got none")
    gaps = [
        fmean(
            _calculate_gap(group, index, share)
            for group in groups.values() for share in _LINKED_SHARES
        )
        for index in range(len(candidates))
    ]
    similar = [
        window for window, gap in zip(candidates, gaps)
        if gap >= max(gaps) - _SIMILAR_GAP
    ]
    return min(similar), gaps


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------

# 기간마다 점수가 나오는 폭이 달라서, 기준값 대신 남는 선의 수를 맞춘다.
_LINKED_SHARES = (0.10, 0.15, 0.20)
# 이만큼 안에서 비슷하면 새로 상장한 회사도 빨리 쓸 수 있는 짧은 쪽을 고른다.
_SIMILAR_GAP = 0.01


def _create_month(
    pairs: set[tuple[str, str]],
    moves: Mapping[str, StockMoves],
    year: int,
    days: range,
    candidates: Sequence[int],
) -> list[PairMonth]:
    rows = zip(*(
        create_links(pairs, moves, days.start, window)
        for window in candidates
    ))
    return [
        PairMonth(
            year, tuple(link.score for link in row),
            count_hits(moves[row[0].seller], moves[row[0].buyer], days),
        )
        for row in rows if all(link.score is not None for link in row)
    ]


def _calculate_gap(
    group: Sequence[PairMonth], index: int, share: float
) -> float:
    scores = sorted((item.scores[index] for item in group), reverse=True)
    lowest = scores[int(len(scores) * share)]
    linked = unlinked = HitCount()
    for item in group:
        if item.scores[index] >= lowest:
            linked += item.count
        else:
            unlinked += item.count
    if linked.rate is None or unlinked.rate is None:
        raise PriceError(
            f"{group[0].year}: expected days a buyer rose on both sides"
            " but got none"
        )
    return linked.rate - unlinked.rate
