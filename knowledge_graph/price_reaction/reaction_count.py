"""공시 뒤와 평소를 나란히 센다. (검증 45, 47)"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from math import exp, lgamma, log

from knowledge_graph.price_reaction.disclosure_days import Role
from knowledge_graph.price_reaction.event_builder import (
    Event,
    StockResult,
)
from knowledge_graph.price_reaction.usual_range import MoveSize

# ---------------------------------------------------------------------------
# 공개: 다른 모듈이 가져다 쓴다. 모양을 바꾸려면 팀과 먼저 정한다.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Tally:
    """total번 중 hits번. expected는 평소의 비율이면 나왔을 횟수다."""

    hits: int
    total: int
    expected: float

    @property
    def is_common_by_chance(self) -> bool:
        """평소와 같아도 이만큼 벗어나는 일이 20번에 한 번보다 잦은지."""
        if self.total == 0:
            return True
        return _find_chance(self.hits, self.total, self.expected) > 0.05


@dataclass(frozen=True)
class RoleCount:
    """평소를 모르는 공시는 ups에만 들어간다."""

    role: Role
    stock_count: int
    ups: Tally
    big_ups: Tally
    big_downs: Tally


def count_reactions(
    results: Iterable[StockResult],
    role: Role,
    chosen: Collection[Event] | None = None,
) -> RoleCount:
    """공시가 많은 종목의 평소가 그만큼 더 들어가게, 공시마다 더한다.

    chosen을 주면 그 공시만 센다.
    """
    chosen_keys = None if chosen is None else set(map(_get_key, chosen))
    ups = total = 0
    expected = expected_up = expected_down = 0.0
    sizes: list[MoveSize] = []
    stock_codes = set()
    for result in results:
        # 견줄 공시 없던 날이 하루도 없으면 비교할 수 없다.
        if result.quiet_days == 0:
            continue
        known_days = _count_known(result)
        for event in result.events:
            if event.role is not role:
                continue
            if chosen_keys is not None and _get_key(event) not in chosen_keys:
                continue
            stock_codes.add(result.stock_code)
            total += 1
            ups += event.move.excess > 0
            expected += result.quiet_ups / result.quiet_days
            if event.usual is None or known_days == 0:
                continue
            sizes.append(event.size)
            expected_up += result.quiet_sizes[MoveSize.BIG_UP] / known_days
            expected_down += (
                result.quiet_sizes[MoveSize.BIG_DOWN] / known_days
            )
    return RoleCount(
        role, len(stock_codes), Tally(ups, total, expected),
        Tally(sizes.count(MoveSize.BIG_UP), len(sizes), expected_up),
        Tally(sizes.count(MoveSize.BIG_DOWN), len(sizes), expected_down),
    )


# ---------------------------------------------------------------------------
# 도우미: 이 파일 안에서만 쓴다. 이름 앞에 _를 붙인다.
# ---------------------------------------------------------------------------


def _get_key(event: Event) -> tuple:
    return event.stock_code, event.role, event.start_day


def _count_known(result: StockResult) -> int:
    sizes = result.quiet_sizes
    return sizes.total() - sizes[MoveSize.UNKNOWN]


def _find_chance(hits: int, total: int, expected: float) -> float:
    """평소 비율로 total번 했을 때 이만큼 많거나 적게 나올 확률(이항분포)."""
    share = expected / total
    if share <= 0 or share >= 1:
        return 1.0 if hits == round(expected) else 0.0
    many = sum(
        _find_probability(i, total, share) for i in range(hits, total + 1)
    )
    few = sum(_find_probability(i, total, share) for i in range(hits + 1))
    return min(1.0, 2 * min(many, few))


def _find_probability(hits: int, total: int, share: float) -> float:
    # 횟수가 많으면 곱한 값이 너무 커져서 로그로 계산한다.
    ways = lgamma(total + 1) - lgamma(hits + 1) - lgamma(total - hits + 1)
    return exp(ways + hits * log(share) + (total - hits) * log(1 - share))
