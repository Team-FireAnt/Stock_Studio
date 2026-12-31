"""그은 선이 그 뒤에 맞았는지 센다. (검증 56)"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from knowledge_graph.co_movement.link_score import Link
from knowledge_graph.co_movement.stock_moves import StockMoves

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


# 고객사가 오른 날의 기준. 결과를 재는 자라서 결과를 보고 바꾸지 않는다.
BUYER_RISE = 0.03


@dataclass(frozen=True)
class HitCount:
    """hits는 total번 중 공급사가 시장 평균보다 더 오른 횟수다."""

    hits: int = 0
    total: int = 0

    def __add__(self, other: "HitCount") -> "HitCount":
        return HitCount(self.hits + other.hits, self.total + other.total)

    @property
    def rate(self) -> float | None:
        """센 적이 없으면 0이 아니라 None이다."""
        return self.hits / self.total if self.total else None


@dataclass(frozen=True)
class LinkResult:
    """linked는 선이 있는 짝, unlinked는 점수가 기준보다 낮은 짝이다."""

    linked: HitCount = HitCount()
    unlinked: HitCount = HitCount()
    linked_pairs: int = 0
    unlinked_pairs: int = 0
    unknown_pairs: int = 0

    def __add__(self, other: "LinkResult") -> "LinkResult":
        return LinkResult(
            self.linked + other.linked,
            self.unlinked + other.unlinked,
            self.linked_pairs + other.linked_pairs,
            self.unlinked_pairs + other.unlinked_pairs,
            self.unknown_pairs + other.unknown_pairs,
        )


def check_links(
    links: Iterable[Link],
    moves: Mapping[str, StockMoves],
    days: range,
    threshold: float,
) -> LinkResult:
    """days는 선을 그은 뒤의 거래일이다. 점수를 모르는 짝은 세지 않는다."""
    result = LinkResult()
    for link in links:
        result += _check_link(link, moves, days, threshold)
    return result


def find_rise_days(
    follower: StockMoves, leader: StockMoves, days: range
) -> tuple[list[int], list[int]]:
    """leader가 오른 날을 (follower도 시장 평균보다 더 오른 날, 아닌 날)로."""
    hits, misses = [], []
    for i in days:
        excess = follower.excesses[i]
        if _has_risen(leader.returns[i]) and excess is not None:
            (hits if excess > 0 else misses).append(i)
    return hits, misses


def count_hits(
    follower: StockMoves, leader: StockMoves, days: range
) -> HitCount:
    """leader가 오른 날만 센다."""
    hits, misses = find_rise_days(follower, leader, days)
    return HitCount(len(hits), len(hits) + len(misses))


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _check_link(
    link: Link,
    moves: Mapping[str, StockMoves],
    days: range,
    threshold: float,
) -> LinkResult:
    # 저장한 뒤에 사라진 종목은 그달의 가격도 없다.
    if link.score is None or not {link.seller, link.buyer} <= moves.keys():
        return LinkResult(unknown_pairs=1)
    count = count_hits(moves[link.seller], moves[link.buyer], days)
    if link.score >= threshold:
        return LinkResult(linked=count, linked_pairs=1)
    return LinkResult(unlinked=count, unlinked_pairs=1)


def _has_risen(change: float | None) -> bool:
    return change is not None and change >= BUYER_RISE
